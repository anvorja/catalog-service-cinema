"""Calificar una película: solo quien fue (QR validado en booking-service)."""
import httpx

from app.core.config import settings
from tests.conftest import bearer, pelicula, token

ASISTIO = {"has_used_ticket": True, "first_name": "Ana"}


def calificar(client, score=5, t=None):
    return client.post("/api/v1/movies/1/rate", headers=bearer(t), json={"score": score, "review": "Muy buena"})


def test_quien_fue_califica_una_vez(client, booking):
    pelicula(theater_ids=())
    booking.handler = lambda req: httpx.Response(200, json=ASISTIO)
    r = calificar(client)
    assert r.status_code == 201 and r.json()["author"] == "Ana"
    req = booking.peticiones[-1]
    assert req.url.params["user_email"] == "ana@cinemaplus.co" and req.headers["X-Internal-Token"] == "interno-de-pruebas"
    assert calificar(client, 1).status_code == 409
    detalle = client.get("/api/v1/movies/1").json()
    assert (detalle["average_rating"], detalle["rating_count"]) == (5.0, 1)
    assert client.get("/api/v1/movies/1/my-rating", headers=bearer()).json()["score"] == 5
    assert len(client.get("/api/v1/movies/1/ratings").json()) == 1


def test_quien_no_fue_no_califica(client, booking):
    pelicula(theater_ids=())
    booking.handler = lambda req: httpx.Response(200, json={"has_used_ticket": False})
    assert calificar(client).status_code == 403


def test_con_booking_caido_no_se_le_dice_que_no_fue(client, booking):
    pelicula(theater_ids=())

    def caido(req):
        raise httpx.ConnectError("sin red", request=req)
    booking.handler = caido
    assert calificar(client).status_code == 503
    booking.handler = lambda req: httpx.Response(500)
    assert calificar(client).status_code == 503


def test_tokens_que_no_sirven(client, booking):
    pelicula(theater_ids=())
    booking.handler = lambda req: httpx.Response(200, json=ASISTIO)
    assert client.post("/api/v1/movies/1/rate", json={"score": 5}).status_code == 401
    assert calificar(client, t=token(tipo="refresh")).status_code == 401
    assert calificar(client, t=token(minutos=-1)).status_code == 401
    assert calificar(client, 6).status_code == 422


def test_sin_secreto_no_se_acepta_ningun_token(client, booking, monkeypatch):
    # Con JWT_SECRET vacío, un token firmado con la clave vacía pasaba la verificación.
    import base64
    import hashlib
    import hmac
    import json
    pelicula(theater_ids=())
    booking.handler = lambda req: httpx.Response(200, json=ASISTIO)
    monkeypatch.setattr(settings, "JWT_SECRET", "")

    def parte(datos: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(datos).encode()).rstrip(b"=").decode()
    # PyJWT ya no firma con la clave vacía: el token falso se arma a mano.
    cuerpo = f'{parte({"alg": "HS256", "typ": "JWT"})}.{parte({"sub": "ana@cinemaplus.co", "type": "access", "exp": 9999999999})}'
    firma = base64.urlsafe_b64encode(hmac.new(b"", cuerpo.encode(), hashlib.sha256).digest()).rstrip(b"=").decode()
    falso = f"{cuerpo}.{firma}"
    assert calificar(client, t=falso).status_code == 503


def test_pelicula_que_no_existe(client):
    assert calificar(client).status_code == 404


def _sin(campo):
    """Un token bien firmado al que le falta un claim."""
    import jwt
    from datetime import datetime, timedelta, timezone
    claims = {"sub": "ana@cinemaplus.co", "type": "access", "exp": datetime.now(timezone.utc) + timedelta(minutes=30)}
    del claims[campo]
    return jwt.encode(claims, "secreto-de-pruebas-de-32-caracteres-minimo", algorithm="HS256")


def test_token_sin_tipo_o_sin_vencimiento_no_califica(client):
    pelicula(theater_ids=())
    for campo in ("type", "exp"):
        assert calificar(client, t=_sin(campo)).status_code == 401, campo

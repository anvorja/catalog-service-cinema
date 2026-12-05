"""Solo valen los tokens que firma auth-service con su clave privada (RS256); aquí se validan con la pública."""
import base64
import hashlib
import hmac
import json
import time

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from tests import claves
from tests.conftest import bearer

PROTEGIDA = "/api/v1/movies/1/my-rating"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def test_un_token_de_auth_abre_la_cuenta_de_resenas(client):
    assert client.get(PROTEGIDA, headers=bearer(claves.token())).status_code not in (401, 503)


def test_un_token_firmado_con_otra_clave_no_abre_la_cuenta_de_resenas(client):
    otra = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    falso = claves.firmar(json.loads(json.dumps({"sub": "ana@cinemaplus.co", "type": "access", "iss": claves.ISSUER,
                                                 "exp": int(time.time()) + 600})), clave=otra)
    assert client.get(PROTEGIDA, headers=bearer(falso)).status_code == 401


def test_un_token_hs256_firmado_con_la_clave_publica_no_abre_la_cuenta_de_resenas(client):
    """La confusión de algoritmos: tener la clave pública no permite firmar un HS256 que pase."""
    publica = claves.PRIVADA.public_key().public_bytes(serialization.Encoding.PEM,
                                                       serialization.PublicFormat.SubjectPublicKeyInfo)
    cabecera = _b64(json.dumps({"alg": "HS256", "typ": "JWT", "kid": claves.KID}).encode())
    cuerpo = _b64(json.dumps({"sub": "ana@cinemaplus.co", "type": "access", "iss": claves.ISSUER,
                              "exp": int(time.time()) + 600}).encode())
    firma = _b64(hmac.new(publica, f"{cabecera}.{cuerpo}".encode(), hashlib.sha256).digest())
    assert client.get(PROTEGIDA, headers=bearer(f"{cabecera}.{cuerpo}.{firma}")).status_code == 401


def test_un_token_de_otro_emisor_o_de_refresco_no_abre_la_cuenta_de_resenas(client):
    assert client.get(PROTEGIDA, headers=bearer(claves.token(iss="otro"))).status_code == 401
    assert client.get(PROTEGIDA, headers=bearer(claves.token(tipo="refresh"))).status_code == 401


def test_con_auth_sin_contestar_responde_503_y_no_cierra_la_sesion(client, jwks):
    jwks.caido = True
    r = client.get(PROTEGIDA, headers=bearer(claves.token()))
    assert r.status_code == 503

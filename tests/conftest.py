"""
Las pruebas usan un Postgres y un Redis desechables: cada corrida empieza con el esquema vacío y cada prueba vacía las
tablas y Redis. Se fijan aquí, encima de cualquier variable o .env, para no tocar nunca la base de desarrollo.
Los datos llegan como en producción, por los eventos de admin-service y booking-service; booking se simula.
"""
import asyncio
import os
from datetime import datetime, timedelta, timezone

os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "postgresql://ci:ci@localhost:5432/ci")
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/15")
os.environ["JWT_SECRET"] = "secreto-de-pruebas-de-32-caracteres-minimo"
os.environ["INTERNAL_SERVICE_TOKEN"] = "interno-de-pruebas"
os.environ["BOOKING_SERVICE_URL"] = "http://booking.pruebas"
os.environ["KAFKA_ENABLED"] = "false"

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
import jwt  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.core.cache import cache  # noqa: E402
from app.core.database import SessionLocal, engine  # noqa: E402
from app.kafka import consumer  # noqa: E402
from app.main import app, prepare_database  # noqa: E402

# Funciones lejos en el futuro: así «aún no empieza» no depende de la hora en que corran las pruebas.
FUTURO = "2030-06-01"
IMAGEN = "https://res.cloudinary.com/cinema/image/upload/poster.jpg"


@pytest.fixture(scope="session", autouse=True)
def _esquema():
    assert engine.url.database == "ci" or "test" in engine.url.database, "Las pruebas solo corren en una base de pruebas"
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    prepare_database()


@pytest.fixture(autouse=True)
def _limpio():
    with engine.begin() as conn:
        # La sala de 10x10 que crea el arranque se conserva.
        conn.execute(text(
            "TRUNCATE movies, theaters, theater_movies, movie_showtimes, movie_ratings, processed_events "
            "RESTART IDENTITY CASCADE"
        ))
    cache._client, cache._available, cache._retry_at = None, None, 0.0
    cache._get_client().flushdb()
    yield
    cache._client, cache._available, cache._retry_at = None, None, 0.0


@pytest.fixture
def booking(monkeypatch):
    """booking-service simulado: cada prueba pone su respuesta en booking.handler."""
    class Booking:
        handler = staticmethod(lambda req: httpx.Response(200, json={"seats": []}))
        peticiones: list[httpx.Request] = []

    def transporte(req):
        Booking.peticiones.append(req)
        return Booking.handler(req)

    real = httpx.Client
    monkeypatch.setattr(httpx, "Client", lambda **kw: real(transport=httpx.MockTransport(transporte), **kw))
    return Booking


@pytest.fixture
def client(booking):
    # Sin «with»: no arranca el lifespan (Kafka), solo la API.
    return TestClient(app)


def evento(topic, **payload):
    asyncio.run(consumer._HANDLERS[topic](payload, SessionLocal))


def teatro(theater_id=1, name="Unicentro"):
    evento("theater.created", theater_id=theater_id, name=name, location="Cali", description=None)


def pelicula(movie_id=1, title="Dune", theater_ids=(1,), **cambios):
    datos = {
        "movie_id": movie_id, "title": title, "description": "Arena y especia.", "genre": "Ciencia ficción",
        "duration": 155, "rating": "PG-13", "price": 20000.0, "director": "Denis Villeneuve", "country": "EE. UU.",
        "status": "IN_THEATERS", "is_presale": False, "release_date": "2026-11-01", "max_capacity": 100,
        "available_tickets": 100, "poster_url": IMAGEN, "backdrop_url": IMAGEN, "detail_1_url": IMAGEN,
        "detail_2_url": IMAGEN, "theater_ids": list(theater_ids),
    } | cambios
    evento("movie.created", **datos)


def funcion(showtime_id=1, movie_id=1, theater_id=1, show_date=FUTURO, show_time="18:10", hall_template_id=1, **c):
    evento("showtime.created", showtime_id=showtime_id, movie_id=movie_id, theater_id=theater_id,
           show_date=show_date, show_time=show_time, format=c.get("format", "TWO_D_DUBBED"),
           capacity=c.get("capacity", 100), available_tickets=c.get("available_tickets", 100),
           hall_number=c.get("hall_number"), hall_template_id=hall_template_id)


def token(email="ana@cinemaplus.co", tipo="access", minutos=30):
    exp = datetime.now(timezone.utc) + timedelta(minutes=minutos)
    return jwt.encode({"sub": email, "type": tipo, "exp": exp}, "secreto-de-pruebas-de-32-caracteres-minimo", algorithm="HS256")


def bearer(valor=None):
    return {"Authorization": f"Bearer {valor or token()}"}

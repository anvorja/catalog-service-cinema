"""Redis caído: se trabaja sin caché y se vuelve a usar cuando regresa."""
from app.core.cache import cache
from app.core.config import settings
from tests.conftest import pelicula


def test_sin_redis_la_cartelera_responde(client, monkeypatch):
    pelicula(theater_ids=())
    monkeypatch.setattr(settings, "REDIS_URL", "redis://localhost:1/0")
    cache._client, cache._available = None, None
    assert client.get("/api/v1/movies/home").status_code == 200
    assert client.get("/api/v1/movies/1/showtimes").status_code == 200


def test_la_cache_vuelve_cuando_redis_regresa(client, monkeypatch):
    url = settings.REDIS_URL
    monkeypatch.setattr(settings, "REDIS_URL", "redis://localhost:1/0")
    cache._client, cache._available = None, None
    assert cache._get_client() is None
    monkeypatch.setattr(settings, "REDIS_URL", url)
    assert cache._get_client() is None  # aún dentro de la espera
    cache._retry_at = 0.0  # pasaron los 30 s
    assert cache._get_client() is not None

"""Un evento se procesa dentro de la traza de quien lo publicó, también en el hilo del handler y en la cola de errores."""
import asyncio
import json
from types import SimpleNamespace

from app.core import telemetry
from app.core.database import SessionLocal
from app.kafka import consumer, producer

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
HEADERS = ((("traceparent", f"00-{TRACE_ID}-00f067aa0ba902b7-01".encode())),)


def _mensaje(topic, payload):
    return SimpleNamespace(topic=topic, value=json.dumps(payload).encode(), headers=HEADERS)


def test_el_handler_corre_en_la_traza_del_evento(monkeypatch):
    vistos = []

    async def handler(payload, db_factory):
        vistos.append(telemetry.current_trace_id())
    monkeypatch.setitem(consumer._HANDLERS, "movie.deactivated", handler)
    monkeypatch.setattr(consumer, "checked", lambda topic, raw: json.loads(raw))

    asyncio.run(consumer._process(_mensaje("movie.deactivated", {"movie_id": 1}), SessionLocal))

    assert vistos == [TRACE_ID]


def test_la_cola_de_errores_sigue_la_traza(monkeypatch):
    enviados = []

    class Producer:
        async def send_and_wait(self, topic, value=None, headers=None):
            enviados.append((topic, dict(headers or [])))

    async def _get_producer():
        return Producer()
    monkeypatch.setattr(producer, "_get_producer", _get_producer)

    asyncio.run(consumer._process(_mensaje("movie.deactivated", {"sin": "campos"}), SessionLocal))

    [(topic, headers)] = enviados
    assert topic == "movie.deactivated.dlq" and TRACE_ID in headers["traceparent"].decode()


def test_la_respuesta_trae_el_id_de_la_peticion(client):
    request_id = client.get("/api/v1/movies").headers[telemetry.REQUEST_ID_HEADER]
    assert len(request_id) == 32 and int(request_id, 16)

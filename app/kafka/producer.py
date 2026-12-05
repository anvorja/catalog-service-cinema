# app/kafka/producer.py
# catalog-service solo publica en las colas de errores (<topic>.dlq).
import json
import ssl
from typing import Any

from aiokafka import AIOKafkaProducer

from app.core.config import settings
from app.core.telemetry import kafka_headers

_producer: AIOKafkaProducer | None = None


async def _get_producer() -> AIOKafkaProducer:
    """Se conecta en el primer uso: en funcionamiento normal no hay nada que publicar."""
    global _producer
    if _producer is None:
        producer = AIOKafkaProducer(
            bootstrap_servers=settings.KAFKA_BOOTSTRAP_SERVERS,
            security_protocol=settings.KAFKA_SECURITY_PROTOCOL,
            sasl_mechanism="PLAIN",
            sasl_plain_username=settings.KAFKA_API_KEY,
            sasl_plain_password=settings.KAFKA_API_SECRET,
            ssl_context=ssl.create_default_context(),
            value_serializer=lambda v: json.dumps(v, default=str).encode("utf-8"),
            acks="all",
            request_timeout_ms=5000,  # un nodo que muere sin avisar no contesta nunca: no esperarlo 40 s
            enable_idempotence=True,
        )
        try:
            await producer.start()
        except BaseException:  # incluye la cancelación al apagar el servicio
            await producer.stop()
            raise
        _producer = producer
    return _producer


async def stop_producer() -> None:
    global _producer
    if _producer is not None:
        await _producer.stop()
        _producer = None


async def publish_event(topic: str, payload: dict[str, Any]) -> None:
    """Lanza la excepción si falla: quien llama decide qué hacer con el mensaje."""
    producer = await _get_producer()
    await producer.send_and_wait(topic, value=payload, headers=kafka_headers())

# app/core/config.py
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    PROJECT_NAME: str = "Catalog Service"
    VERSION: str = "1.0.0"

    DATABASE_URL: str
    REDIS_URL: str = ""
    CACHE_HOME_TTL: int = 120
    CACHE_DEFAULT_TTL: int = 300

    # Kafka — consume payment.success para decrementar available_tickets
    KAFKA_ENABLED: bool = False
    KAFKA_BOOTSTRAP_SERVERS: str = ""
    # SASL_SSL: Confluent (producción). PLAINTEXT: Kafka en Docker (desarrollo).
    KAFKA_SECURITY_PROTOCOL: str = "SASL_SSL"
    KAFKA_API_KEY: str = ""
    KAFKA_API_SECRET: str = ""
    # Default = group_id histórico de producción, sin variable nueva en Render.
    # Local lo sobreescribe con sufijo "-local" — dev y prod comparten el
    # mismo cluster de Confluent Cloud, y sin distinguir el group_id ambos
    # entornos terminan en el MISMO grupo de consumidores.
    KAFKA_GROUP_ID: str = "catalog-service-group"
    CATALOG_EVENT_IDEMPOTENCY_TTL: int = 60 * 60 * 24 * 7

    # URL interna al booking-service (para consultar occupied-seats)
    BOOKING_SERVICE_URL: str = "http://localhost:8004"

    # Secreto compartido para llamar a rutas /internal/* de booking-service.
    # Debe coincidir con INTERNAL_SERVICE_TOKEN en booking-service-cinema —
    # ver ARCHITECTURE.md, "Aislamiento de base de datos por servicio".
    INTERNAL_SERVICE_TOKEN: str = ""

    # Los tokens los firma auth-service con RS256; aquí se validan con su clave pública (app/core/tokens.py).
    JWT_JWKS_URL: str = "http://auth-service:8005/api/v1/auth/jwks.json"
    JWT_ISSUER: str = "cinemaplus-auth"

    DEBUG: bool = False

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": True,
        "extra": "ignore",
    }


settings = Settings()

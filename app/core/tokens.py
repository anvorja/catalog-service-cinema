# app/core/tokens.py — igual en los servicios en Python que validan tokens.
"""
Valida los tokens de acceso que emite auth-service. Van firmados con RS256 y solo auth tiene la clave privada: aquí se
valida con la pública, que auth publica en JWT_JWKS_URL y que se guarda en memoria. Ningún otro servicio puede
fabricar un token.

Si auth no contesta y todavía no hay clave guardada, la petición recibe 503 (no se pudo comprobar), no 401 (el token
es malo): así la persona no pierde la sesión por un tropiezo de auth.
"""
import jwt
from fastapi import HTTPException, status

from app.core.config import settings

ALGORITHM = "RS256"

# Guarda las claves y el JWKS en memoria; ante un kid que no conoce, vuelve a pedirlo (una clave rotada).
_jwks = jwt.PyJWKClient(settings.JWT_JWKS_URL, cache_keys=True, lifespan=600, timeout=5)


def access_claims(token: str) -> dict | None:
    """Los claims de un token de acceso válido, o None si no lo es: firma, emisor, vencimiento o tipo."""
    try:
        key = _jwks.get_signing_key_from_jwt(token).key
    except jwt.PyJWKClientConnectionError:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "No se pudo comprobar la sesión. Intenta de nuevo.")
    except (jwt.PyJWKClientError, jwt.DecodeError):
        return None
    try:
        claims = jwt.decode(token, key, algorithms=[ALGORITHM], issuer=settings.JWT_ISSUER,
                            options={"require": ["exp", "sub", "type", "iss"]})
    except jwt.InvalidTokenError:
        return None
    # El refresh dura 7 días: solo sirve en auth-service para pedir un access nuevo.
    return claims if claims.get("type") == "access" and claims.get("sub") else None

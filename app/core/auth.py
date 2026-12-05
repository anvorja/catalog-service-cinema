# app/core/auth.py — catalog-service
#
# Dependency para extraer el email del usuario autenticado desde el JWT Bearer token.
# Usa el mismo secret que auth-service (fuente de verdad de autenticación).
# El JWT contiene: sub=user_email, type=access.
#
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from app.core.config import settings

_bearer = HTTPBearer(auto_error=False)


def get_current_user_email(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """
    Extrae el email del usuario del JWT Bearer token.
    Lanza 401 si el token no está presente, está mal firmado o expirado.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación requerido.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not settings.JWT_SECRET:
        # Sin secreto, un token firmado con la clave vacía pasaría la verificación.
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Autenticación no configurada")
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.JWT_SECRET,
            algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["exp", "sub", "type"]},
        )
        user_email: str | None = payload.get("sub")
        # El refresh dura 7 días: solo sirve en auth-service para pedir un access nuevo.
        if not user_email or payload.get("type") != "access":
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token inválido.",
            )
        return user_email
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado.",
            headers={"WWW-Authenticate": "Bearer"},
        )

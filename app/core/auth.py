# app/core/auth.py — catalog-service
#
# Dependency para extraer el email del usuario autenticado desde el JWT Bearer token, firmado por auth-service con
# RS256 y validado con su clave pública (app/core/tokens.py). El JWT contiene: sub=user_email, type=access.
#
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core import tokens

_bearer = HTTPBearer(auto_error=False)


def get_current_user_email(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str:
    """
    Extrae el email del usuario del JWT Bearer token.
    Lanza 401 si el token no está presente, está mal firmado o expirado; 503 si no se pudo comprobar.
    """
    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de autenticación requerido.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    claims = tokens.access_claims(credentials.credentials)
    if claims is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return claims["sub"]

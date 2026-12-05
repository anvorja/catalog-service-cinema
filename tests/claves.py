"""
Claves de las pruebas: un par RSA nuevo en cada corrida (ninguna clave privada queda en el repositorio) y un JWKS en
memoria en lugar del de auth-service.
"""
import json
from datetime import datetime, timedelta, timezone

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core import tokens

ISSUER = "cinemaplus-auth"
PRIVADA = rsa.generate_private_key(public_exponent=65537, key_size=2048)
KID = "clave-de-pruebas"
JWK = {**json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(PRIVADA.public_key())), "kid": KID, "alg": "RS256", "use": "sig"}


class JwksEnMemoria:
    """Hace de auth-service: entrega la clave pública de las pruebas, o falla como si auth no contestara."""
    caido = False

    def get_signing_key_from_jwt(self, token):
        if self.caido:
            raise jwt.PyJWKClientConnectionError("auth-service no contesta")
        header = jwt.get_unverified_header(token)
        if header.get("kid") != KID:
            raise jwt.PyJWKClientError("Unable to find a signing key that matches")
        return jwt.PyJWK(JWK)


def firmar(claims: dict, clave=PRIVADA, kid=KID) -> str:
    return jwt.encode(claims, clave, algorithm="RS256", headers={"kid": kid})


def token(email="ana@cinemaplus.co", tipo="access", minutos=30, **cambios) -> str:
    claims = {"sub": email, "type": tipo, "iss": ISSUER, "exp": datetime.now(timezone.utc) + timedelta(minutes=minutos)}
    return firmar({**claims, **cambios})


def instalar(monkeypatch) -> JwksEnMemoria:
    jwks = JwksEnMemoria()
    monkeypatch.setattr(tokens, "_jwks", jwks)
    return jwks

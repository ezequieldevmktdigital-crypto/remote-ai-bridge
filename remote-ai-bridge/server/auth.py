"""Autenticação Bearer compartilhada pelos servidores HTTP e REST.

O token nunca fica no código nem no repositório. Ele é lido da variável de
ambiente ``REMOTE_AI_BRIDGE_TOKEN`` e precisa ter pelo menos 32 caracteres.
Sem token válido configurado, as rotas protegidas falham fechadas.
"""

from __future__ import annotations

import hmac
import json
import os
from collections.abc import Mapping, Sequence
from typing import Any

TOKEN_ENV = "REMOTE_AI_BRIDGE_TOKEN"
MIN_TOKEN_LENGTH = 32


class AuthConfigError(RuntimeError):
    """Configuração de autenticação ausente ou fraca demais."""


def configured_token(env: Mapping[str, str] | None = None) -> str | None:
    """Retorna o token configurado, ou ``None`` se ausente/fraco."""
    values = os.environ if env is None else env
    token = values.get(TOKEN_ENV, "").strip()
    if len(token) < MIN_TOKEN_LENGTH:
        return None
    return token


def require_token(env: Mapping[str, str] | None = None) -> str:
    """Retorna o token ou levanta erro antes de expor qualquer servidor."""
    token = configured_token(env)
    if token is None:
        raise AuthConfigError(
            f"Defina {TOKEN_ENV} com um segredo de pelo menos "
            f"{MIN_TOKEN_LENGTH} caracteres antes de iniciar o servidor HTTP. "
            "Gere um com: python -c \"import secrets; "
            "print(secrets.token_urlsafe(32))\""
        )
    return token


def bearer_authorized(header: str | None, expected_token: str) -> bool:
    """Confere um cabeçalho ``Authorization: Bearer <token>``."""
    if not header:
        return False
    scheme, separator, presented = header.partition(" ")
    if not separator or scheme.lower() != "bearer":
        return False
    presented = presented.strip()
    if not presented:
        return False
    return hmac.compare_digest(presented, expected_token)


class BearerAuthMiddleware:
    """Middleware ASGI que exige Bearer token nas rotas protegidas.

    Se ``token`` for ``None``, o token é lido do ambiente a cada requisição;
    isso permite ao servidor REST falhar fechado quando nada foi configurado.
    """

    def __init__(
        self,
        app: Any,
        token: str | None = None,
        protected_prefixes: Sequence[str] | None = None,
    ) -> None:
        self.app = app
        self.token = token
        self.protected_prefixes = tuple(protected_prefixes or ())

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not self._is_protected(scope):
            await self.app(scope, receive, send)
            return

        expected = self.token or configured_token()
        if expected is None:
            await self._reject(
                send,
                status=503,
                detail=(
                    "Autenticação não configurada no servidor. "
                    f"Defina {TOKEN_ENV} antes de usar esta rota."
                ),
            )
            return

        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        if not bearer_authorized(headers.get("authorization"), expected):
            await self._reject(
                send,
                status=401,
                detail="Token Bearer ausente ou inválido.",
                authenticate=True,
            )
            return

        await self.app(scope, receive, send)

    def _is_protected(self, scope: dict) -> bool:
        if not self.protected_prefixes:
            return True
        path = scope.get("path", "")
        return path.startswith(self.protected_prefixes)

    @staticmethod
    async def _reject(
        send: Any,
        *,
        status: int,
        detail: str,
        authenticate: bool = False,
    ) -> None:
        body = json.dumps({"detail": detail}).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        if authenticate:
            headers.append((b"www-authenticate", b"Bearer"))
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": headers,
            }
        )
        await send({"type": "http.response.body", "body": body})

"""Autenticação Bearer compartilhada pelos servidores HTTP e REST.

O token nunca fica no código nem no repositório. Ele é lido da variável de
ambiente ``REMOTE_AI_BRIDGE_TOKEN`` e precisa ter pelo menos 32 caracteres.
Sem token válido configurado, as rotas protegidas falham fechadas.

Tentativas de autenticação que falham são limitadas por cliente: depois de
``REMOTE_AI_BRIDGE_AUTH_MAX_FAILURES`` falhas dentro da janela, novas
tentativas daquele cliente recebem ``429`` durante o bloqueio, mesmo com o
token correto. Isso torna adivinhação do token inviável também como defesa
em profundidade, além do token longo e da rede privada. Um acerto limpa o
contador do cliente.

A chave do limite é o endereço de origem visto pelo servidor. Atrás do
``tailscale serve`` esse endereço é o loopback do proxy, então na prática o
limite funciona como um limite global da bridge — comportamento aceitável
para um servidor de um único usuário, e mais seguro do que confiar em
cabeçalhos ``X-Forwarded-For`` que um cliente direto poderia falsificar.
"""

from __future__ import annotations

import hmac
import json
import math
import os
import threading
import time
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from typing import Any

TOKEN_ENV = "REMOTE_AI_BRIDGE_TOKEN"
MIN_TOKEN_LENGTH = 32

MAX_FAILURES_ENV = "REMOTE_AI_BRIDGE_AUTH_MAX_FAILURES"
WINDOW_SECONDS_ENV = "REMOTE_AI_BRIDGE_AUTH_WINDOW_SECONDS"
LOCKOUT_SECONDS_ENV = "REMOTE_AI_BRIDGE_AUTH_LOCKOUT_SECONDS"
DEFAULT_MAX_FAILURES = 10
DEFAULT_WINDOW_SECONDS = 300
DEFAULT_LOCKOUT_SECONDS = 300
# Teto de clientes acompanhados ao mesmo tempo, para o próprio limitador
# não virar um vetor de consumo de memória.
MAX_TRACKED_CLIENTS = 1024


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


def _positive_int_env(env: Mapping[str, str], name: str, default: int) -> int:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise AuthConfigError(f"{name} inválida: {raw!r}.") from error
    if value < 1:
        raise AuthConfigError(f"{name} precisa ser pelo menos 1: {value}.")
    return value


class AuthRateLimiter:
    """Limita falhas de autenticação por cliente, com bloqueio temporário.

    ``clock`` é injetável para os testes controlarem o tempo sem esperar.
    """

    def __init__(
        self,
        max_failures: int = DEFAULT_MAX_FAILURES,
        window_seconds: int = DEFAULT_WINDOW_SECONDS,
        lockout_seconds: int = DEFAULT_LOCKOUT_SECONDS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_failures < 1 or window_seconds < 1 or lockout_seconds < 1:
            raise AuthConfigError(
                "Limite de autenticação precisa de valores positivos."
            )
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.lockout_seconds = lockout_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._failures: dict[str, deque[float]] = {}
        self._locked_until: dict[str, float] = {}

    @classmethod
    def from_env(
        cls, env: Mapping[str, str] | None = None
    ) -> "AuthRateLimiter":
        values = os.environ if env is None else env
        return cls(
            max_failures=_positive_int_env(
                values, MAX_FAILURES_ENV, DEFAULT_MAX_FAILURES
            ),
            window_seconds=_positive_int_env(
                values, WINDOW_SECONDS_ENV, DEFAULT_WINDOW_SECONDS
            ),
            lockout_seconds=_positive_int_env(
                values, LOCKOUT_SECONDS_ENV, DEFAULT_LOCKOUT_SECONDS
            ),
        )

    def retry_after(self, client: str) -> int:
        """Segundos restantes de bloqueio do cliente, ou 0 se liberado."""
        now = self._clock()
        with self._lock:
            return self._retry_after_locked(client, now)

    def record_failure(self, client: str) -> int:
        """Registra uma falha; retorna o bloqueio restante, se ele começou."""
        now = self._clock()
        with self._lock:
            remaining = self._retry_after_locked(client, now)
            if remaining:
                return remaining
            self._prune(now)
            failures = self._failures.setdefault(client, deque())
            failures.append(now)
            if len(failures) >= self.max_failures:
                self._locked_until[client] = now + self.lockout_seconds
                self._failures.pop(client, None)
                return self.lockout_seconds
            return 0

    def record_success(self, client: str) -> None:
        """Um acerto limpa falhas e bloqueio anteriores do cliente."""
        with self._lock:
            self._failures.pop(client, None)
            self._locked_until.pop(client, None)

    def _retry_after_locked(self, client: str, now: float) -> int:
        locked_until = self._locked_until.get(client)
        if locked_until is None:
            return 0
        remaining = locked_until - now
        if remaining <= 0:
            self._locked_until.pop(client, None)
            return 0
        return math.ceil(remaining)

    def _prune(self, now: float) -> None:
        cutoff = now - self.window_seconds
        for client in list(self._failures):
            failures = self._failures[client]
            while failures and failures[0] <= cutoff:
                failures.popleft()
            if not failures:
                del self._failures[client]
        for client, locked_until in list(self._locked_until.items()):
            if locked_until <= now:
                del self._locked_until[client]
        # Se ainda assim houver clientes demais, descarta os registros mais
        # antigos; o teto existe só para limitar memória.
        while len(self._failures) + len(self._locked_until) > MAX_TRACKED_CLIENTS:
            if self._failures:
                oldest = min(
                    self._failures, key=lambda c: self._failures[c][0]
                )
                del self._failures[oldest]
            elif self._locked_until:
                oldest = min(self._locked_until, key=self._locked_until.get)
                del self._locked_until[oldest]
            else:  # pragma: no cover - inalcançável com o teto positivo
                break


class BearerAuthMiddleware:
    """Middleware ASGI que exige Bearer token nas rotas protegidas.

    Se ``token`` for ``None``, o token é lido do ambiente a cada requisição;
    isso permite ao servidor REST falhar fechado quando nada foi configurado.
    Falhas de autenticação passam pelo ``rate_limiter`` (criado a partir do
    ambiente quando não informado).
    """

    def __init__(
        self,
        app: Any,
        token: str | None = None,
        protected_prefixes: Sequence[str] | None = None,
        rate_limiter: AuthRateLimiter | None = None,
    ) -> None:
        self.app = app
        self.token = token
        self.protected_prefixes = tuple(protected_prefixes or ())
        self.rate_limiter = rate_limiter or AuthRateLimiter.from_env()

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

        client = self._client_key(scope)
        retry_after = self.rate_limiter.retry_after(client)
        if retry_after:
            await self._reject_rate_limited(send, retry_after)
            return

        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }
        if not bearer_authorized(headers.get("authorization"), expected):
            self.rate_limiter.record_failure(client)
            await self._reject(
                send,
                status=401,
                detail="Token Bearer ausente ou inválido.",
                authenticate=True,
            )
            return

        self.rate_limiter.record_success(client)
        await self.app(scope, receive, send)

    @staticmethod
    def _client_key(scope: dict) -> str:
        client = scope.get("client")
        if client and client[0]:
            return str(client[0])
        return "desconhecido"

    def _is_protected(self, scope: dict) -> bool:
        if not self.protected_prefixes:
            return True
        path = scope.get("path", "")
        return path.startswith(self.protected_prefixes)

    async def _reject_rate_limited(self, send: Any, retry_after: int) -> None:
        await self._reject(
            send,
            status=429,
            detail=(
                "Muitas tentativas de autenticação que falharam. "
                f"Tente de novo em {retry_after} segundos."
            ),
            retry_after=retry_after,
        )

    @staticmethod
    async def _reject(
        send: Any,
        *,
        status: int,
        detail: str,
        authenticate: bool = False,
        retry_after: int | None = None,
    ) -> None:
        body = json.dumps({"detail": detail}).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        if authenticate:
            headers.append((b"www-authenticate", b"Bearer"))
        if retry_after is not None:
            headers.append(
                (b"retry-after", str(retry_after).encode("ascii"))
            )
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": headers,
            }
        )
        await send({"type": "http.response.body", "body": body})

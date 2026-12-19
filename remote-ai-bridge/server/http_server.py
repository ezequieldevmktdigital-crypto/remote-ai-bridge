"""Servidor MCP por Streamable HTTP com autenticação Bearer (Passo 6).

Uso local primeiro, a partir da pasta interna ``remote-ai-bridge``:

    $env:REMOTE_AI_BRIDGE_TOKEN = "<segredo com 32+ caracteres>"
    .\\.venv\\Scripts\\python.exe -m server.http_server

Por padrão escuta só em ``127.0.0.1:8765``, na rota ``/mcp``. Para testar
pelo Tailscale, defina ``REMOTE_AI_BRIDGE_HOST`` com o IP ``100.x`` da
máquina na tailnet (``tailscale ip -4``). Não use ``0.0.0.0`` nem exponha
na internet pública: o token é uma barreira, não um convite.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass

import uvicorn
from mcp.server.transport_security import TransportSecuritySettings

from server.approval import ApprovalGate
from server.auth import (
    AuthConfigError,
    AuthRateLimiter,
    BearerAuthMiddleware,
    require_token,
)
from server.mcp_server import mcp

HOST_ENV = "REMOTE_AI_BRIDGE_HOST"
PORT_ENV = "REMOTE_AI_BRIDGE_PORT"
ALLOWED_HOSTS_ENV = "REMOTE_AI_BRIDGE_ALLOWED_HOSTS"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


@dataclass(frozen=True)
class HttpConfig:
    host: str
    port: int
    token: str
    allowed_hosts: tuple[str, ...]


def _allowed_hosts(host: str, env: Mapping[str, str]) -> tuple[str, ...]:
    configured = [
        item.strip()
        for item in env.get(ALLOWED_HOSTS_ENV, "").split(",")
        if item.strip()
    ]
    if configured:
        return tuple(configured)
    if host in {"0.0.0.0", "::"}:
        raise AuthConfigError(
            f"Escutar em {host} exige {ALLOWED_HOSTS_ENV} com os hosts "
            "autorizados. Prefira o IP do Tailscale (100.x) em "
            f"{HOST_ENV} em vez de abrir para todas as interfaces."
        )
    hosts = [host, f"{host}:*"]
    if host in LOOPBACK_HOSTS:
        hosts.extend(["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*"])
    return tuple(dict.fromkeys(hosts))


def load_config(env: Mapping[str, str] | None = None) -> HttpConfig:
    values = os.environ if env is None else env
    host = values.get(HOST_ENV, DEFAULT_HOST).strip() or DEFAULT_HOST
    raw_port = values.get(PORT_ENV, str(DEFAULT_PORT)).strip()
    try:
        port = int(raw_port)
    except ValueError as error:
        raise AuthConfigError(f"{PORT_ENV} inválida: {raw_port!r}.") from error
    if not 1 <= port <= 65535:
        raise AuthConfigError(f"{PORT_ENV} fora do intervalo: {port}.")
    # Valida já na carga os limites de tentativas de autenticação, para uma
    # configuração inválida falhar na subida e não na primeira requisição.
    AuthRateLimiter.from_env(values)
    # Idem para a aprovação local (popup): configuração inválida falha
    # na subida, não no primeiro comando.
    ApprovalGate.from_env(values)
    return HttpConfig(
        host=host,
        port=port,
        token=require_token(values),
        allowed_hosts=_allowed_hosts(host, values),
    )


def create_app(
    config: HttpConfig | None = None,
    rate_limiter: AuthRateLimiter | None = None,
) -> BearerAuthMiddleware:
    cfg = config or load_config()
    app = mcp.streamable_http_app(
        streamable_http_path="/mcp",
        json_response=True,
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=list(cfg.allowed_hosts),
            allowed_origins=[],
        ),
        host=cfg.host,
    )
    return BearerAuthMiddleware(
        app, token=cfg.token, rate_limiter=rate_limiter
    )


def main() -> None:
    cfg = load_config()
    print(f"Remote AI Bridge MCP em http://{cfg.host}:{cfg.port}/mcp")
    print("Autenticação Bearer ativa. Ctrl+C encerra.")
    uvicorn.run(create_app(cfg), host=cfg.host, port=cfg.port)


if __name__ == "__main__":
    main()

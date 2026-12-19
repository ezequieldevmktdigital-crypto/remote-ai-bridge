"""Aprovação local (popup) para ações perigosas da bridge.

Decisão do usuário em 2026-12-19: a regra "bash só com aprovação minha a
cada comando exato" deixa de ser só procedural no chat e passa a ser
imposta pelo servidor. Com ``REMOTE_AI_BRIDGE_LOCAL_APPROVAL`` ligado, toda
chamada à ferramenta ``bash`` e toda abertura de sessão de tela
(``screen_session`` com ``action=start``) mostram uma janela no próprio PC
com a ação exata e só prosseguem após o clique em "Aprovar". Negar, fechar
a janela, deixar o tempo expirar ou qualquer falha da interface gráfica
nega a ação (fail closed): nada executa.

Nesta versão não há allowlist: com a aprovação local ligada, o popup
aparece para todo ``bash`` e toda abertura de tela. O padrão é desligado
para não quebrar instalações existentes; a ativação é feita definindo a
variável de ambiente no PC (ver ``.env.example``).

Cada decisão é registrada em ``workspace/approval_actions.log`` com
timestamp, ferramenta, decisão e o hash SHA-256 do detalhe mostrado —
nunca o comando em texto puro nem conteúdo digitado.

O aprovador é injetável (``ApprovalGate(approver=...)``) para os testes
usarem um aprovador falso sem abrir janela. O tkinter só é importado
quando um diálogo real é pedido, então importar este módulo não exige
interface gráfica.
"""

from __future__ import annotations

import hashlib
import json
import os
import queue
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG_PATH = PROJECT_ROOT / "workspace" / "approval_actions.log"

ENABLED_ENV = "REMOTE_AI_BRIDGE_LOCAL_APPROVAL"
TIMEOUT_ENV = "REMOTE_AI_BRIDGE_APPROVAL_TIMEOUT_SECONDS"
DEFAULT_TIMEOUT_SECONDS = 60
MAX_TIMEOUT_SECONDS = 3600

_TRUE_VALUES = {"1", "true", "yes", "on", "sim"}
_FALSE_VALUES = {"", "0", "false", "no", "off", "nao", "não"}

# Decisões possíveis de um pedido de aprovação.
APPROVED = "aprovado"
DENIED = "negado"
TIMEOUT = "timeout"
ERROR = "erro"


class ApprovalConfigError(RuntimeError):
    """Configuração de aprovação local inválida."""


class ApprovalDeniedError(PermissionError):
    """A aprovação local não foi concedida; a ação não deve prosseguir."""

    def __init__(self, decision: str, message: str) -> None:
        super().__init__(message)
        self.decision = decision


@dataclass(frozen=True)
class ApprovalRequest:
    """O que será mostrado ao usuário no popup."""

    tool: str
    title: str
    detail: str


class Approver(Protocol):
    """Quem decide um pedido: retorna APPROVED, DENIED, TIMEOUT ou ERROR."""

    def request_approval(
        self, request: ApprovalRequest, timeout_seconds: int
    ) -> str:  # pragma: no cover - protocolo
        ...


class TkApprover:
    """Diálogo tkinter topmost com Aprovar/Negar e contagem regressiva.

    Roda numa thread dedicada para não travar o servidor além da chamada
    que aguarda a decisão. O foco inicial fica em "Negar" e Enter/Esc
    negam, para aprovação nunca acontecer por acidente. Qualquer falha
    (sem display, sem tkinter, erro de GUI) retorna ERROR, que o gate
    trata como negação.
    """

    def request_approval(
        self, request: ApprovalRequest, timeout_seconds: int
    ) -> str:
        results: queue.Queue[str] = queue.Queue(maxsize=1)
        thread = threading.Thread(
            target=self._run_dialog,
            args=(request, timeout_seconds, results),
            name="remote-ai-bridge-approval",
            daemon=True,
        )
        thread.start()
        # Margem sobre o timeout do diálogo: se a thread da GUI travar,
        # a decisão é timeout (nega) em vez de prender a chamada.
        thread.join(timeout_seconds + 5)
        try:
            return results.get_nowait()
        except queue.Empty:
            return TIMEOUT

    @staticmethod
    def _run_dialog(
        request: ApprovalRequest,
        timeout_seconds: int,
        results: queue.Queue[str],
    ) -> None:
        decision = ERROR
        try:
            decision = _show_dialog(request, timeout_seconds)
        except Exception:
            decision = ERROR
        try:
            results.put_nowait(decision)
        except queue.Full:  # pragma: no cover - decisão já entregue
            pass


def _show_dialog(request: ApprovalRequest, timeout_seconds: int) -> str:
    import tkinter as tk
    from tkinter import scrolledtext

    outcome: dict[str, str] = {"decision": DENIED}
    deadline = time.monotonic() + timeout_seconds

    root = tk.Tk()
    try:
        root.title("Remote AI Bridge — aprovação necessária")
        root.attributes("-topmost", True)
        root.resizable(True, True)
        root.minsize(520, 320)

        def finish(decision: str) -> None:
            outcome["decision"] = decision
            root.destroy()

        tk.Label(
            root,
            text=request.title,
            font=("Segoe UI", 12, "bold"),
            anchor="w",
            justify="left",
            wraplength=640,
        ).pack(fill="x", padx=16, pady=(14, 6))

        detail = scrolledtext.ScrolledText(
            root, height=10, wrap="word", font=("Consolas", 10)
        )
        detail.insert("1.0", request.detail)
        detail.configure(state="disabled")
        detail.pack(fill="both", expand=True, padx=16, pady=6)

        countdown = tk.Label(root, anchor="w", justify="left")
        countdown.pack(fill="x", padx=16, pady=(2, 6))

        buttons = tk.Frame(root)
        buttons.pack(fill="x", padx=16, pady=(0, 14))
        deny_button = tk.Button(
            buttons, text="Negar", width=16, command=lambda: finish(DENIED)
        )
        deny_button.pack(side="right", padx=(8, 0))
        approve_button = tk.Button(
            buttons,
            text="Aprovar",
            width=16,
            command=lambda: finish(APPROVED),
        )
        approve_button.pack(side="right")

        # Enter/Esc/fechar a janela negam; aprovação só com clique (ou
        # espaço com o botão Aprovar focado manualmente).
        root.bind("<Return>", lambda _event: finish(DENIED))
        root.bind("<Escape>", lambda _event: finish(DENIED))
        root.protocol("WM_DELETE_WINDOW", lambda: finish(DENIED))

        def tick() -> None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                finish(TIMEOUT)
                return
            countdown.configure(
                text=(
                    "Sem aprovação, a ação é negada automaticamente em "
                    f"{int(remaining) + 1}s."
                )
            )
            root.after(250, tick)

        tick()
        root.update_idletasks()
        width = max(root.winfo_reqwidth(), 560)
        height = max(root.winfo_reqheight(), 360)
        x = max((root.winfo_screenwidth() - width) // 2, 0)
        y = max((root.winfo_screenheight() - height) // 3, 0)
        root.geometry(f"{width}x{height}+{x}+{y}")
        root.lift()
        root.focus_force()
        deny_button.focus_set()
        root.mainloop()
    finally:
        try:
            root.destroy()
        except Exception:
            pass
    return outcome["decision"]


def _parse_enabled(env: Mapping[str, str]) -> bool:
    raw = env.get(ENABLED_ENV, "").strip().lower()
    if raw in _TRUE_VALUES:
        return True
    if raw in _FALSE_VALUES:
        return False
    raise ApprovalConfigError(
        f"{ENABLED_ENV} inválida: {raw!r}. Use 1/true para ligar ou "
        "0/false para desligar."
    )


def _parse_timeout(env: Mapping[str, str]) -> int:
    raw = env.get(TIMEOUT_ENV, "").strip()
    if not raw:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        value = int(raw)
    except ValueError as error:
        raise ApprovalConfigError(f"{TIMEOUT_ENV} inválida: {raw!r}.") from error
    if not 1 <= value <= MAX_TIMEOUT_SECONDS:
        raise ApprovalConfigError(
            f"{TIMEOUT_ENV} fora do intervalo 1-{MAX_TIMEOUT_SECONDS}: {value}."
        )
    return value


class ApprovalGate:
    """Portão de aprovação local aplicado antes de ações perigosas.

    Desligado, ``require`` passa direto (comportamento anterior à v0.10.0).
    Ligado, pede a decisão ao aprovador e só retorna se for APPROVED;
    qualquer outra decisão levanta ``ApprovalDeniedError``.
    """

    def __init__(
        self,
        enabled: bool = False,
        timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
        approver: Approver | None = None,
        log_path: Path | None = None,
    ) -> None:
        if not 1 <= timeout_seconds <= MAX_TIMEOUT_SECONDS:
            raise ApprovalConfigError(
                "Tempo de aprovação fora do intervalo "
                f"1-{MAX_TIMEOUT_SECONDS}: {timeout_seconds}."
            )
        self.enabled = enabled
        self.timeout_seconds = timeout_seconds
        self.approver = approver or TkApprover()
        self.log_path = log_path or DEFAULT_LOG_PATH
        # Um popup por vez: pedidos simultâneos esperam na fila em vez de
        # empilhar janelas (e cada um continua com seu próprio timeout
        # contado a partir de quando a janela abre).
        self._lock = threading.Lock()

    @classmethod
    def from_env(
        cls, env: Mapping[str, str] | None = None
    ) -> "ApprovalGate":
        values = os.environ if env is None else env
        return cls(
            enabled=_parse_enabled(values),
            timeout_seconds=_parse_timeout(values),
        )

    def require(self, tool: str, title: str, detail: str) -> None:
        """Exige aprovação local para a ação; levanta se não aprovada."""
        if not self.enabled:
            return
        request = ApprovalRequest(tool=tool, title=title, detail=detail)
        with self._lock:
            try:
                decision = self.approver.request_approval(
                    request, self.timeout_seconds
                )
            except Exception:
                decision = ERROR
        self._log(request, decision)
        if decision == APPROVED:
            return
        if decision == TIMEOUT:
            raise ApprovalDeniedError(
                decision,
                "Aprovação local expirou sem resposta no PC; "
                "a ação foi negada e nada foi executado.",
            )
        if decision == ERROR:
            raise ApprovalDeniedError(
                decision,
                "Não foi possível mostrar o popup de aprovação local "
                "no PC; por segurança, a ação foi negada e nada foi "
                "executado.",
            )
        raise ApprovalDeniedError(
            decision,
            "Aprovação local negada no PC; nada foi executado.",
        )

    def _log(self, request: ApprovalRequest, decision: str) -> None:
        entry = {
            "at": datetime.now(timezone.utc).isoformat(),
            "tool": request.tool,
            "decision": decision,
            "detail_sha256": hashlib.sha256(
                request.detail.encode("utf-8")
            ).hexdigest(),
        }
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            # Falha de log não aprova nem bloqueia a decisão já tomada.
            pass

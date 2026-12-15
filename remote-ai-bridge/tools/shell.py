"""Execução de comandos (ferramenta bash).

Decisão do usuário em 2026-12-15: cada comando exige a aprovação prévia
dele para aquele comando exato, mostrada no chat antes da execução. Não é
execução livre. As barreiras do transporte continuam valendo: token Bearer
obrigatório e acesso só pela rede privada (Tailscale). Limites técnicos:
tempo máximo por comando e teto de saída, para um comando travado não
prender o servidor.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = PROJECT_ROOT / "workspace"
MAX_OUTPUT_CHARS = 20_000
DEFAULT_TIMEOUT = 60
MAX_TIMEOUT = 300


def run_command(command: str, timeout: int = DEFAULT_TIMEOUT, cwd: str | None = None) -> dict:
    """Executa um comando no shell do sistema e retorna saída e código."""
    if not command.strip():
        raise ValueError("Comando vazio.")
    timeout = max(1, min(int(timeout), MAX_TIMEOUT))
    workdir = Path(cwd) if cwd else WORKSPACE
    if not workdir.is_dir():
        raise FileNotFoundError(f"Pasta de trabalho não existe: {workdir}")

    if os.name == "nt":
        argv = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command]
    else:
        argv = ["/bin/bash", "-lc", command]

    try:
        completed = subprocess.run(
            argv,
            cwd=str(workdir),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
        )
        return {
            "command": command,
            "exit_code": completed.returncode,
            "stdout": completed.stdout[-MAX_OUTPUT_CHARS:],
            "stderr": completed.stderr[-MAX_OUTPUT_CHARS:],
            "timed_out": False,
        }
    except subprocess.TimeoutExpired as error:
        stdout = error.stdout.decode("utf-8", "replace") if isinstance(error.stdout, bytes) else (error.stdout or "")
        stderr = error.stderr.decode("utf-8", "replace") if isinstance(error.stderr, bytes) else (error.stderr or "")
        return {
            "command": command,
            "exit_code": None,
            "stdout": stdout[-MAX_OUTPUT_CHARS:],
            "stderr": stderr[-MAX_OUTPUT_CHARS:],
            "timed_out": True,
        }

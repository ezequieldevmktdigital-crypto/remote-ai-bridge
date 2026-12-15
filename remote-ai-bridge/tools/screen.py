"""Captura de tela, clique e digitação (ferramentas screen_*).

Decisão do usuário em 2026-12-15: sessão aprovada por tempo limitado, com
sessões de até 30 minutos. Fora de uma sessão ativa, captura, clique,
digitação e teclas são recusados pelo servidor. Dentro da sessão, cada
ação é registrada em ``screen_actions.log`` (sem o conteúdo digitado).
Nunca digitar senhas ou códigos; a tela de bloqueio e os pedidos de
administrador do Windows ficam fora do alcance desta ferramenta.
"""

from __future__ import annotations

import base64
import io
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = PROJECT_ROOT / "screen_actions.log"
MAX_SESSION_MINUTES = 30
MAX_CAPTURE_WIDTH = 1600
MAX_TYPE_CHARS = 2000

_session: dict = {"started_at": None, "expires_at": None}


def _log(action: str, **details) -> None:
    entry = {
        "at": datetime.now(timezone.utc).isoformat(),
        "action": action,
        **details,
    }
    try:
        with LOG_PATH.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        pass


def start_session(minutes: int = 10) -> dict:
    """Abre uma sessão de tela por até MAX_SESSION_MINUTES minutos."""
    minutes = int(minutes)
    if minutes < 1 or minutes > MAX_SESSION_MINUTES:
        raise ValueError(
            f"Sessão deve durar de 1 a {MAX_SESSION_MINUTES} minutos."
        )
    now = time.monotonic()
    _session["started_at"] = now
    _session["expires_at"] = now + minutes * 60
    _log("session_start", minutes=minutes)
    return session_status()


def stop_session() -> dict:
    """Encerra a sessão de tela imediatamente."""
    was_active = _session["expires_at"] is not None
    _session["started_at"] = None
    _session["expires_at"] = None
    if was_active:
        _log("session_stop")
    return session_status()


def session_status() -> dict:
    """Retorna se há sessão ativa e quanto tempo resta."""
    expires = _session["expires_at"]
    if expires is None:
        return {"active": False, "remaining_seconds": 0}
    remaining = int(expires - time.monotonic())
    if remaining <= 0:
        _session["started_at"] = None
        _session["expires_at"] = None
        _log("session_expired")
        return {"active": False, "remaining_seconds": 0}
    return {"active": True, "remaining_seconds": remaining}


def _require_session() -> None:
    if not session_status()["active"]:
        raise PermissionError(
            "Sem sessão de tela ativa. Peça a aprovação do usuário e "
            "abra uma sessão com screen_session antes."
        )


def _require_windows() -> None:
    if os.name != "nt":
        raise RuntimeError("Captura e entrada de tela só funcionam no Windows.")


def capture_screen() -> dict:
    """Captura a tela principal e retorna a imagem em base64 (JPEG)."""
    _require_session()
    _require_windows()
    from PIL import ImageGrab

    image = ImageGrab.grab()
    original_width, original_height = image.size
    if original_width > MAX_CAPTURE_WIDTH:
        height = int(original_height * MAX_CAPTURE_WIDTH / original_width)
        image = image.resize((MAX_CAPTURE_WIDTH, height))
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, format="JPEG", quality=70)
    data = buffer.getvalue()
    _log("capture", bytes=len(data), width=image.size[0], height=image.size[1])
    return {
        "mime_type": "image/jpeg",
        "image_base64": base64.b64encode(data).decode("ascii"),
        "width": image.size[0],
        "height": image.size[1],
        "original_width": original_width,
        "original_height": original_height,
        "remaining_seconds": session_status()["remaining_seconds"],
    }


def _screen_size() -> tuple[int, int]:
    import ctypes

    user32 = ctypes.windll.user32
    return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def click(x: int, y: int, button: str = "left", clicks: int = 1) -> dict:
    """Clica numa posição da tela, com x e y de 0 a 1000."""
    _require_session()
    if not (0 <= int(x) <= 1000 and 0 <= int(y) <= 1000):
        raise ValueError("x e y devem ficar entre 0 e 1000.")
    if button not in ("left", "right", "middle"):
        raise ValueError("Botão deve ser left, right ou middle.")
    clicks = int(clicks)
    if clicks not in (1, 2):
        raise ValueError("clicks deve ser 1 ou 2.")
    _require_windows()

    import ctypes

    width, height = _screen_size()
    pixel_x = int(int(x) / 1000 * (width - 1))
    pixel_y = int(int(y) / 1000 * (height - 1))
    user32 = ctypes.windll.user32
    user32.SetCursorPos(pixel_x, pixel_y)
    flags = {
        "left": (0x0002, 0x0004),
        "right": (0x0008, 0x0010),
        "middle": (0x0020, 0x0040),
    }[button]
    for _ in range(clicks):
        user32.mouse_event(flags[0], 0, 0, 0, 0)
        user32.mouse_event(flags[1], 0, 0, 0, 0)
        time.sleep(0.05)
    _log("click", x=int(x), y=int(y), button=button, clicks=clicks)
    return {
        "x": int(x),
        "y": int(y),
        "button": button,
        "clicks": clicks,
        "remaining_seconds": session_status()["remaining_seconds"],
    }


def type_text(text: str) -> dict:
    """Digita um texto na janela em foco. Nunca digite senhas ou códigos."""
    _require_session()
    if not text:
        raise ValueError("Texto vazio.")
    if len(text) > MAX_TYPE_CHARS:
        raise ValueError(f"Texto com no máximo {MAX_TYPE_CHARS} caracteres.")
    _require_windows()

    import ctypes
    from ctypes import wintypes

    class KeyBdInput(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(wintypes.ULONG)),
        ]

    class Input(ctypes.Structure):
        class _Union(ctypes.Union):
            _fields_ = [("ki", KeyBdInput)]

        _anonymous_ = ("u",)
        _fields_ = [("type", wintypes.DWORD), ("u", _Union)]

    user32 = ctypes.windll.user32
    for char in text:
        for flags in (0x0004, 0x0004 | 0x0002):  # UNICODE, depois KEYUP
            event = Input(type=1)
            event.ki = KeyBdInput(
                wVk=0,
                wScan=ord(char),
                dwFlags=flags,
                time=0,
                dwExtraInfo=None,
            )
            user32.SendInput(1, ctypes.byref(event), ctypes.sizeof(Input))
        time.sleep(0.01)
    _log("type", chars=len(text))
    return {
        "chars": len(text),
        "remaining_seconds": session_status()["remaining_seconds"],
    }


_VIRTUAL_KEYS = {
    "enter": 0x0D,
    "tab": 0x09,
    "esc": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "space": 0x20,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "ctrl": 0x11,
    "alt": 0x12,
    "shift": 0x10,
    **{f"f{i}": 0x6F + i for i in range(1, 13)},
}
_ALLOWED_COMBOS = {
    "ctrl+a", "ctrl+c", "ctrl+v", "ctrl+x", "ctrl+z", "ctrl+s",
    "ctrl+f", "alt+tab", "shift+tab",
}


def press_key(keys: str) -> dict:
    """Aperta uma tecla ou combinação permitida, como enter ou ctrl+c."""
    _require_session()
    normalized = keys.strip().lower()
    parts = normalized.split("+")
    if len(parts) > 1 and normalized not in _ALLOWED_COMBOS:
        raise ValueError(f"Combinação não permitida: {keys}")
    if any(part not in _VIRTUAL_KEYS for part in parts):
        raise ValueError(f"Tecla não permitida: {keys}")
    _require_windows()

    import ctypes

    user32 = ctypes.windll.user32
    for part in parts:
        user32.keybd_event(_VIRTUAL_KEYS[part], 0, 0, 0)
    for part in reversed(parts):
        user32.keybd_event(_VIRTUAL_KEYS[part], 0, 0x0002, 0)
    _log("key", keys=normalized)
    return {
        "keys": normalized,
        "remaining_seconds": session_status()["remaining_seconds"],
    }

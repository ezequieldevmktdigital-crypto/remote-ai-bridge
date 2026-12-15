
from pathlib import Path

import os
import time

# Diretório autorizado para operações com arquivos
PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = PROJECT_ROOT / "workspace"

WORKSPACE.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 1_000_000  # 1 MB
MAX_GREP_FILES = 20_000  # teto de arquivos varridos por grep
MAX_GREP_SECONDS = 20.0  # teto de tempo por grep

# Pastas extras somente de leitura, nomeadas pelo usuário, no formato
# nome=caminho;nome=caminho. Exemplo no Windows:
# documentos=C:\Users\SEU_USUARIO\OneDrive\Documentos;disco-c=C:\
# Caminhos com prefixo (documentos/...) só podem ser lidos, nunca escritos.
READ_ROOTS_ENV = "REMOTE_AI_BRIDGE_READ_ROOTS"

_SENSITIVE_NAMES = {
    "credentials", "credentials.json", "token.json", "id_rsa",
    "id_ed25519", "id_ecdsa", ".npmrc", ".netrc", "login data",
    "cookies", "web data", "local state",
}
_SENSITIVE_DIRS = {".ssh", ".aws", ".gnupg", ".azure", ".kube", ".git"}
_SENSITIVE_SUFFIXES = {".pem", ".key", ".pfx", ".p12"}
_SKIP_DIRS = {".git", ".venv", "node_modules", "__pycache__"}


def read_roots() -> dict:
    """Retorna as pastas extras de leitura configuradas e existentes."""
    raw = os.environ.get(READ_ROOTS_ENV, "")
    roots = {}
    for entry in raw.split(";"):
        entry = entry.strip()
        if not entry or "=" not in entry:
            continue
        name, _, path = entry.partition("=")
        name = name.strip().lower()
        path = path.strip()
        if not name or not path:
            continue
        if not all(c.islower() or c.isdigit() or c == "-" for c in name):
            continue
        candidate = Path(path)
        if candidate.is_dir() and not candidate.is_symlink():
            roots[name] = candidate.resolve()
    return roots


def _is_sensitive(path: Path) -> bool:
    name = path.name.lower()
    return (
        name.startswith(".env")
        or name in _SENSITIVE_NAMES
        or path.suffix.lower() in _SENSITIVE_SUFFIXES
        or bool(_SENSITIVE_DIRS & {part.lower() for part in path.parts})
    )


def _resolve(relative_path: str, write: bool = False):
    """Resolve o caminho dentro do workspace ou de uma pasta de leitura.

    Retorna (alvo, raiz, prefixo). Prefixo vazio significa workspace.
    Escrita só é permitida no workspace.
    """
    if not relative_path or "\x00" in relative_path:
        raise PermissionError("Caminho inválido.")

    requested = Path(relative_path)

    if (
        requested.is_absolute()
        or ".." in requested.parts
        or ":" in relative_path
    ):
        raise PermissionError("Caminho não autorizado.")

    parts = [part for part in requested.parts if part not in ("", ".")]
    roots = read_roots()
    prefix = ""

    if parts and parts[0].lower() in roots:
        if write:
            raise PermissionError(
                "Pasta somente de leitura. Escrita só no workspace."
            )
        prefix = parts[0].lower()
        root = roots[prefix]
        parts = parts[1:]
    else:
        root = WORKSPACE.resolve()

    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            raise PermissionError("Links simbólicos não são permitidos.")

    target = current.resolve()

    try:
        target.relative_to(root)
    except ValueError:
        raise PermissionError("Acesso fora da pasta autorizada bloqueado.")

    return target, root, prefix


def safe_path(relative_path: str) -> Path:
    """Restringe operações às pastas autorizadas e bloqueia links simbólicos."""
    return _resolve(relative_path)[0]

def list_directory(relative_path: str = ".") -> list:
    """Lista arquivos e diretórios autorizados."""

    directory, root, prefix = _resolve(relative_path)

    if not directory.exists():
        raise FileNotFoundError("Diretório não encontrado.")

    if not directory.is_dir():
        raise NotADirectoryError("O caminho não é um diretório.")

    items = []

    for entry in sorted(directory.iterdir(), key=lambda x: x.name.lower()):
        if prefix and _is_sensitive(entry):
            continue

        if entry.is_symlink():
            item_type = "link"
            size = None

        elif entry.is_dir():
            item_type = "directory"
            size = None

        else:
            item_type = "file"
            size = entry.stat().st_size

        items.append({
            "name": entry.name,
            "type": item_type,
            "size": size
        })

    return items

def read_file(relative_path: str) -> str:
    """Lê arquivos de texto dentro do workspace."""

    file_path, root, prefix = _resolve(relative_path)

    if prefix and _is_sensitive(file_path):
        raise PermissionError("Arquivo sensível bloqueado para leitura.")

    if not file_path.exists():
        raise FileNotFoundError("Arquivo não encontrado.")

    if not file_path.is_file():
        raise IsADirectoryError("O caminho não é um arquivo.")

    if file_path.stat().st_size > MAX_FILE_SIZE:
        raise ValueError("Arquivo maior que o limite de 1 MB.")

    return file_path.read_text(encoding="utf-8")

def write_file(relative_path: str, content: str) -> dict:
    """Cria um arquivo novo dentro do workspace."""

    file_path = _resolve(relative_path, write=True)[0]

    if len(content.encode("utf-8")) > MAX_FILE_SIZE:
        raise ValueError("Conteúdo excede o limite de 1 MB.")

    if not file_path.parent.is_dir():
        raise FileNotFoundError("Diretório de destino não encontrado.")

    with file_path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(content)

    return {
        "success": True,
        "path": relative_path,
        "size": file_path.stat().st_size,
        "message": "Arquivo criado com sucesso."
    }

def update_file(relative_path: str, content: str) -> dict:
    """Substitui o conteúdo de um arquivo existente."""

    file_path = _resolve(relative_path, write=True)[0]

    if not file_path.exists():
        raise FileNotFoundError("Arquivo não encontrado.")

    if not file_path.is_file():
        raise IsADirectoryError("O caminho não é um arquivo.")

    if file_path.stat().st_size > MAX_FILE_SIZE:
        raise ValueError("Arquivo original excede o limite de 1 MB.")

    if len(content.encode("utf-8")) > MAX_FILE_SIZE:
        raise ValueError("Novo conteúdo excede o limite de 1 MB.")

    with file_path.open("w", encoding="utf-8", newline="\n") as file:
        file.write(content)

    return {
        "success": True,
        "path": relative_path,
        "size": file_path.stat().st_size,
        "message": "Arquivo atualizado com sucesso."
    }

def grep_files(
    query: str,
    relative_path: str = "."
) -> list:
    """Pesquisa texto nos arquivos do workspace."""

    if not query or not query.strip():
        raise ValueError("Informe um texto para pesquisar.")

    search_root, root, prefix = _resolve(relative_path)

    if not search_root.exists():
        raise FileNotFoundError("Caminho não encontrado.")

    if search_root.is_file():
        files = [search_root]
    elif search_root.is_dir():
        files = []

        for current_dir, dirs, filenames in os.walk(
            search_root,
            followlinks=False
        ):
            dirs[:] = [
                name for name in dirs
                if name not in _SKIP_DIRS
                and not (Path(current_dir) / name).is_symlink()
            ]

            for filename in filenames:
                candidate = Path(current_dir) / filename

                if (
                    not candidate.is_symlink()
                    and candidate.is_file()
                    and not (prefix and _is_sensitive(candidate))
                ):
                    files.append(candidate)
    else:
        raise ValueError("Caminho inválido.")

    results = []
    search_text = query.casefold()
    deadline = time.monotonic() + MAX_GREP_SECONDS
    scanned = 0

    for file_path in files:
        scanned += 1
        if scanned > MAX_GREP_FILES or time.monotonic() > deadline:
            break
        if file_path.stat().st_size > MAX_FILE_SIZE:
            continue

        try:
            content = file_path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        for line_number, line in enumerate(content.splitlines(), start=1):
            if search_text in line.casefold():
                results.append({
                    "file": (
                        f"{prefix}/{file_path.relative_to(root)}"
                        if prefix
                        else str(file_path.relative_to(root))
                    ),
                    "line": line_number,
                    "content": line[:500]
                })

                if len(results) >= 100:
                    return results

    return results
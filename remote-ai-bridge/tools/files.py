
from pathlib import Path

from mcp import os

# Diretório autorizado para operações com arquivos
PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = PROJECT_ROOT / "workspace"

WORKSPACE.mkdir(parents=True, exist_ok=True)

MAX_FILE_SIZE = 1_000_000  # 1 MB


def safe_path(relative_path: str) -> Path:
    """Restringe operações ao workspace e bloqueia links simbólicos."""

    if not relative_path or "\x00" in relative_path:
        raise PermissionError("Caminho inválido.")

    requested = Path(relative_path)

    if (
        requested.is_absolute()
        or ".." in requested.parts
        or ":" in relative_path
    ):
        raise PermissionError("Caminho não autorizado.")

    root = WORKSPACE.resolve()
    current = root

    for part in requested.parts:
        if part in ("", "."):
            continue

        current = current / part

        if current.is_symlink():
            raise PermissionError("Links simbólicos não são permitidos.")

    target = current.resolve()

    try:
        target.relative_to(root)
    except ValueError:
        raise PermissionError("Acesso fora do workspace bloqueado.")

    return target

def list_directory(relative_path: str = ".") -> list:
    """Lista arquivos e diretórios autorizados."""

    directory = safe_path(relative_path)

    if not directory.exists():
        raise FileNotFoundError("Diretório não encontrado.")

    if not directory.is_dir():
        raise NotADirectoryError("O caminho não é um diretório.")

    items = []

    for entry in sorted(directory.iterdir(), key=lambda x: x.name.lower()):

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

    file_path = safe_path(relative_path)

    if not file_path.exists():
        raise FileNotFoundError("Arquivo não encontrado.")

    if not file_path.is_file():
        raise IsADirectoryError("O caminho não é um arquivo.")

    if file_path.stat().st_size > MAX_FILE_SIZE:
        raise ValueError("Arquivo maior que o limite de 1 MB.")

    return file_path.read_text(encoding="utf-8")

def write_file(relative_path: str, content: str) -> dict:
    """Cria um arquivo novo dentro do workspace."""

    file_path = safe_path(relative_path)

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

    file_path = safe_path(relative_path)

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

    search_root = safe_path(relative_path)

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
                if not (Path(current_dir) / name).is_symlink()
            ]

            for filename in filenames:
                candidate = Path(current_dir) / filename

                if not candidate.is_symlink() and candidate.is_file():
                    files.append(candidate)
    else:
        raise ValueError("Caminho inválido.")

    results = []
    search_text = query.casefold()

    for file_path in files:
        if file_path.stat().st_size > MAX_FILE_SIZE:
            continue

        try:
            content = file_path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue

        for line_number, line in enumerate(content.splitlines(), start=1):
            if search_text in line.casefold():
                results.append({
                    "file": str(file_path.relative_to(WORKSPACE)),
                    "line": line_number,
                    "content": line[:500]
                })

                if len(results) >= 100:
                    return results

    return results
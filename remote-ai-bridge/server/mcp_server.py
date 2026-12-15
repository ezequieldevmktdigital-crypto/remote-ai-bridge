"""Servidor MCP do Remote AI Bridge.

O servidor expõe LIST, READ, WRITE, UPDATE e GREP. Todas as operações são
restritas à pasta ``workspace`` pelas regras de ``tools.files``.
"""

from pathlib import Path
import sys
from typing import Annotated

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

# Permite executar tanto com ``mcp dev server/mcp_server.py`` a partir da raiz
# do projeto quanto importando ``server.mcp_server`` como módulo.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from tools.shell import run_command  # noqa: E402
from tools.files import (  # noqa: E402
    grep_files,
    list_directory,
    read_file,
    update_file,
    write_file,
)

mcp = MCPServer(
    "remote-ai-bridge",
    title="Remote AI Bridge",
    description="Acesso controlado aos arquivos autorizados do workspace.",
    instructions=(
        "Use LIST para descobrir arquivos, READ para ler, WRITE para criar, "
        "UPDATE para substituir o conteúdo de um arquivo existente e GREP "
        "para pesquisar texto. Caminhos sem prefixo são relativos à pasta "
        "workspace. Pastas extras somente de leitura configuradas pelo usuário "
        "usam prefixo, por exemplo documentos/, area-de-trabalho/ e "
        "disco-c/. WRITE e UPDATE só funcionam no workspace. BASH executa "
        "comandos no computador do usuário (PowerShell no Windows) somente "
        "depois da aprovação prévia dele para aquele comando exato. Nunca "
        "execute um comando sem essa aprovação."
    ),
    version="0.7.1",
)

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
CREATE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=False,
)
REPLACE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=True,
    open_world_hint=False,
)
PathArg = Annotated[
    str,
    Field(
        min_length=1,
        max_length=500,
        description="Caminho relativo ao workspace ou com prefixo de pasta somente de leitura (documentos/, area-de-trabalho/, disco-c/).",
    ),
]
ContentArg = Annotated[
    str,
    Field(
        max_length=1_000_000,
        description="Conteúdo de texto UTF-8, com no máximo 1 MB.",
    ),
]
QueryArg = Annotated[
    str,
    Field(
        min_length=1,
        max_length=500,
        description="Texto a pesquisar, sem diferenciar maiúsculas.",
    ),
]


class DirectoryItem(BaseModel):
    name: str
    type: str
    size: int | None


class ListResult(BaseModel):
    path: str
    count: int
    items: list[DirectoryItem]


class ReadResult(BaseModel):
    path: str
    content: str


class WriteResult(BaseModel):
    success: bool
    path: str
    size: int
    message: str


class GrepItem(BaseModel):
    file: str
    line: int
    content: str


class GrepResult(BaseModel):
    query: str
    count: int
    results: list[GrepItem]


@mcp.tool(name="list", title="Listar arquivos", annotations=READ_ONLY)
def list_tool(path: PathArg = ".") -> ListResult:
    """Lista arquivos e diretórios dentro do workspace autorizado."""
    try:
        items = list_directory(path)
    except (PermissionError, FileNotFoundError, NotADirectoryError) as error:
        raise ToolError(str(error)) from error

    return ListResult(path=path, count=len(items), items=items)


@mcp.tool(name="read", title="Ler arquivo", annotations=READ_ONLY)
def read_tool(path: PathArg) -> ReadResult:
    """Lê um arquivo de texto UTF-8 dentro do workspace autorizado."""
    try:
        content = read_file(path)
    except UnicodeDecodeError as error:
        raise ToolError("Arquivo não é um texto UTF-8 válido.") from error
    except (
        PermissionError,
        FileNotFoundError,
        IsADirectoryError,
        ValueError,
    ) as error:
        raise ToolError(str(error)) from error

    return ReadResult(path=path, content=content)


@mcp.tool(name="write", title="Criar arquivo", annotations=CREATE)
def write_tool(path: PathArg, content: ContentArg) -> WriteResult:
    """Cria um arquivo novo no workspace. Falha se ele já existir."""
    try:
        result = write_file(path, content)
    except FileExistsError as error:
        raise ToolError(
            "Arquivo já existe. Use UPDATE para substituir o conteúdo."
        ) from error
    except (PermissionError, FileNotFoundError, ValueError) as error:
        raise ToolError(str(error)) from error

    return WriteResult(**result)


@mcp.tool(name="update", title="Atualizar arquivo", annotations=REPLACE)
def update_tool(path: PathArg, content: ContentArg) -> WriteResult:
    """Substitui todo o conteúdo de um arquivo existente no workspace."""
    try:
        result = update_file(path, content)
    except (
        PermissionError,
        FileNotFoundError,
        IsADirectoryError,
        ValueError,
    ) as error:
        raise ToolError(str(error)) from error

    return WriteResult(**result)


@mcp.tool(name="grep", title="Pesquisar texto", annotations=READ_ONLY)
def grep_tool(query: QueryArg, path: PathArg = ".") -> GrepResult:
    """Pesquisa texto nos arquivos do workspace e retorna até 100 linhas."""
    try:
        results = grep_files(query, path)
    except (PermissionError, FileNotFoundError, ValueError) as error:
        raise ToolError(str(error)) from error

    return GrepResult(query=query, count=len(results), results=results)


class BashResult(BaseModel):
    command: str
    exit_code: int | None
    stdout: str
    stderr: str
    timed_out: bool


EXECUTE = ToolAnnotations(
    read_only_hint=False,
    destructive_hint=True,
    idempotent_hint=False,
    open_world_hint=True,
)


@mcp.tool(name="bash", title="Executar comando", annotations=EXECUTE)
def bash_tool(
    command: Annotated[str, Field(min_length=1, max_length=4000, description="Comando a executar (PowerShell no Windows).")],
    timeout: Annotated[int, Field(ge=1, le=300, description="Tempo máximo em segundos.")] = 60,
    cwd: Annotated[str | None, Field(max_length=500, description="Pasta de trabalho; padrão é o workspace.")] = None,
) -> BashResult:
    """Executa um comando aprovado pelo usuário e retorna saída, erro e código.

    Só chame depois que o usuário aprovar este comando exato.
    """
    try:
        result = run_command(command, timeout=timeout, cwd=cwd)
    except (ValueError, FileNotFoundError) as error:
        raise ToolError(str(error)) from error
    return BashResult(**result)


if __name__ == "__main__":
    mcp.run()

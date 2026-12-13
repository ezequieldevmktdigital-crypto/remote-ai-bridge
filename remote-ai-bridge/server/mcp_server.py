"""Servidor MCP do Remote AI Bridge.

Nesta etapa o servidor expõe somente as ferramentas de leitura LIST e READ.
Todas as operações continuam restritas à pasta ``workspace`` pelas regras de
``tools.files``. WRITE, UPDATE e GREP serão registrados em uma etapa posterior.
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

from tools.files import list_directory, read_file  # noqa: E402

mcp = MCPServer(
    "remote-ai-bridge",
    title="Remote AI Bridge",
    description="Acesso somente leitura aos arquivos autorizados do workspace.",
    instructions=(
        "Use LIST para descobrir arquivos e READ para ler arquivos de texto. "
        "Os caminhos são relativos à pasta workspace."
    ),
    version="0.3.0",
)

READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
PathArg = Annotated[
    str,
    Field(
        min_length=1,
        max_length=500,
        description="Caminho relativo à pasta workspace.",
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


if __name__ == "__main__":
    mcp.run()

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

from tools.screen import (  # noqa: E402
    capture_screen,
    click,
    press_key,
    session_status,
    start_session,
    stop_session,
    type_text,
)
from server.approval import ApprovalDeniedError, ApprovalGate  # noqa: E402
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
        "execute um comando sem essa aprovação. As ferramentas SCREEN_* "
        "capturam a tela e clicam/digitam somente dentro de uma sessão de "
        "tela aprovada pelo usuário, de até 30 minutos; fora da sessão o "
        "servidor recusa. Nunca digite senhas ou códigos. Com a aprovação "
        "local ligada no PC, o servidor ainda mostra um popup com a ação "
        "exata antes de executar bash ou abrir sessão de tela, e nega se "
        "o usuário não aprovar na janela."
    ),
    version="0.10.0",
)

# Portão de aprovação local (popup no PC). Por padrão é lido do ambiente
# a cada chamada; os testes podem injetar um gate com aprovador falso.
_approval_gate: ApprovalGate | None = None


def set_approval_gate(gate: ApprovalGate | None) -> None:
    """Injeta o gate de aprovação (testes); ``None`` volta ao ambiente."""
    global _approval_gate
    _approval_gate = gate


def _gate() -> ApprovalGate:
    return _approval_gate or ApprovalGate.from_env()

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

    Só chame depois que o usuário aprovar este comando exato. Com a
    aprovação local ligada, o servidor mostra o comando num popup no PC
    e só executa após o clique em Aprovar.
    """
    if not command.strip():
        raise ToolError("Comando vazio.")
    try:
        _gate().require(
            tool="bash",
            title="Executar este comando no PC?",
            detail=command,
        )
        result = run_command(command, timeout=timeout, cwd=cwd)
    except ApprovalDeniedError as error:
        raise ToolError(str(error)) from error
    except (ValueError, FileNotFoundError) as error:
        raise ToolError(str(error)) from error
    return BashResult(**result)


class ScreenSessionResult(BaseModel):
    active: bool
    remaining_seconds: int


class ScreenCaptureResult(BaseModel):
    mime_type: str
    image_base64: str
    width: int
    height: int
    original_width: int
    original_height: int
    remaining_seconds: int


class ScreenActionResult(BaseModel):
    remaining_seconds: int
    detail: str


SCREEN_READ = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=False,
    open_world_hint=True,
)


@mcp.tool(name="screen_session", title="Sessão de tela", annotations=EXECUTE)
def screen_session_tool(
    action: Annotated[str, Field(description="start, stop ou status.")],
    minutes: Annotated[int, Field(ge=1, le=30, description="Duração da sessão, até 30 minutos.")] = 10,
) -> ScreenSessionResult:
    """Abre, encerra ou consulta a sessão de tela aprovada pelo usuário.

    Só abra uma sessão depois que o usuário aprovar no chat. Com a
    aprovação local ligada, abrir a sessão também exige o clique em
    Aprovar no popup do PC.
    """
    try:
        if action == "start":
            if not 1 <= minutes <= 30:
                raise ValueError("Sessão deve durar de 1 a 30 minutos.")
            _gate().require(
                tool="screen_session",
                title="Abrir sessão de tela?",
                detail=(
                    f"Abrir sessão de tela por {minutes} minutos "
                    "(captura, clique e digitação liberados nesse período)."
                ),
            )
            return ScreenSessionResult(**start_session(minutes))
        if action == "stop":
            return ScreenSessionResult(**stop_session())
        if action == "status":
            return ScreenSessionResult(**session_status())
        raise ValueError("Ação deve ser start, stop ou status.")
    except ApprovalDeniedError as error:
        raise ToolError(str(error)) from error
    except ValueError as error:
        raise ToolError(str(error)) from error


@mcp.tool(name="screen_capture", title="Capturar tela", annotations=SCREEN_READ)
def screen_capture_tool() -> ScreenCaptureResult:
    """Captura a tela principal. Exige sessão de tela ativa."""
    try:
        return ScreenCaptureResult(**capture_screen())
    except (PermissionError, RuntimeError) as error:
        raise ToolError(str(error)) from error


@mcp.tool(name="screen_click", title="Clicar na tela", annotations=EXECUTE)
def screen_click_tool(
    x: Annotated[int, Field(ge=0, le=1000, description="Posição horizontal, 0 a 1000.")],
    y: Annotated[int, Field(ge=0, le=1000, description="Posição vertical, 0 a 1000.")],
    button: Annotated[str, Field(description="left, right ou middle.")] = "left",
    clicks: Annotated[int, Field(ge=1, le=2, description="1 ou 2 cliques.")] = 1,
) -> ScreenActionResult:
    """Clica numa posição da tela. Exige sessão de tela ativa."""
    try:
        result = click(x, y, button=button, clicks=clicks)
    except (PermissionError, RuntimeError, ValueError) as error:
        raise ToolError(str(error)) from error
    return ScreenActionResult(
        remaining_seconds=result["remaining_seconds"],
        detail=f"clique {button} x{clicks} em ({x}, {y})",
    )


@mcp.tool(name="screen_type", title="Digitar na tela", annotations=EXECUTE)
def screen_type_tool(
    text: Annotated[str, Field(min_length=1, max_length=2000, description="Texto a digitar. Nunca senhas ou códigos.")],
) -> ScreenActionResult:
    """Digita um texto na janela em foco. Exige sessão de tela ativa."""
    try:
        result = type_text(text)
    except (PermissionError, RuntimeError, ValueError) as error:
        raise ToolError(str(error)) from error
    return ScreenActionResult(
        remaining_seconds=result["remaining_seconds"],
        detail=f"{result['chars']} caracteres digitados",
    )


@mcp.tool(name="screen_key", title="Tecla na tela", annotations=EXECUTE)
def screen_key_tool(
    keys: Annotated[str, Field(min_length=1, max_length=20, description="Tecla ou combinação permitida, como enter ou ctrl+c.")],
) -> ScreenActionResult:
    """Aperta uma tecla permitida. Exige sessão de tela ativa."""
    try:
        result = press_key(keys)
    except (PermissionError, RuntimeError, ValueError) as error:
        raise ToolError(str(error)) from error
    return ScreenActionResult(
        remaining_seconds=result["remaining_seconds"],
        detail=f"tecla {result['keys']}",
    )


if __name__ == "__main__":
    mcp.run()

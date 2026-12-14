
from fastapi import FastAPI, HTTPException
from datetime import datetime, timezone

from tools.files import (
    list_directory,
    read_file,
    write_file,
    update_file,
    grep_files
)

from pydantic import BaseModel, Field

from server.auth import BearerAuthMiddleware

class FileWriteRequest(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=1_000_000)

class FileUpdateRequest(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    content: str = Field(max_length=1_000_000)

app = FastAPI(
    title="Remote AI Bridge",
    description=(
        "Servidor de comunicação entre Muse AI e Windows 11. "
        "As rotas /files/* exigem Authorization: Bearer com o token de "
        "REMOTE_AI_BRIDGE_TOKEN; sem token configurado, elas falham fechadas."
    ),
    version="0.3.0"
)
app.add_middleware(BearerAuthMiddleware, protected_prefixes=("/files/",))


@app.get("/")
async def home():
    return {
        "message": "Remote AI Bridge está funcionando!",
        "status": "online"
    }


@app.get("/health")
async def health():
    return {
        "status": "healthy",
        "server": "Remote AI Bridge",
        "timestamp": datetime.now(timezone.utc).isoformat()
    }


@app.get("/files/list")
async def list_files(path: str = "."):
    try:
        items = list_directory(path)

        return {
            "path": path,
            "count": len(items),
            "items": items
        }

    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error))
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except NotADirectoryError as error:
        raise HTTPException(status_code=400, detail=str(error))


@app.get("/files/read")
async def read_files(path: str):
    try:
        content = read_file(path)

        return {
            "path": path,
            "content": content
        }

    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error))
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))
    except IsADirectoryError as error:
        raise HTTPException(status_code=400, detail=str(error))
    except ValueError as error:
        raise HTTPException(status_code=413, detail=str(error))
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=415,
            detail="Arquivo não é um texto UTF-8 válido."
        )
@app.post("/files/write")
async def write_files(request: FileWriteRequest):
    try:
        return write_file(request.path, request.content)

    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error))

    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))

    except FileExistsError as error:
        raise HTTPException(status_code=409, detail=str(error))

    except ValueError as error:
        raise HTTPException(status_code=413, detail=str(error))


@app.put("/files/update")
async def update_files(request: FileUpdateRequest):
    try:
        return update_file(request.path, request.content)

    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error))

    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))

    except IsADirectoryError as error:
        raise HTTPException(status_code=400, detail=str(error))

    except ValueError as error:
        raise HTTPException(status_code=413, detail=str(error))


@app.get("/files/grep")
async def grep(
    query: str,
    path: str = "."
):
    try:
        results = grep_files(query, path)

        return {
            "query": query,
            "count": len(results),
            "results": results
        }

    except PermissionError as error:
        raise HTTPException(status_code=403, detail=str(error))

    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error))

    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error))
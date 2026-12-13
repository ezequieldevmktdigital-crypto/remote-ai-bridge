# remote-ai-bridge

Servidor em Python para acesso controlado aos arquivos da pasta
`remote-ai-bridge/workspace`.

## Estado atual

- API REST com FastAPI em `remote-ai-bridge/server/main.py`.
- Servidor MCP em `remote-ai-bridge/server/mcp_server.py`.
- Ferramentas MCP registradas: `list`, `read`, `write`, `update` e `grep`,
  todas restritas à pasta `workspace`.
- Streamable HTTP, autenticação e Tailscale ainda não estão ativos. Não exponha
  o servidor na rede antes de concluir a autenticação.

## Instalar

Requer Python 3.11 ou superior.

```powershell
cd remote-ai-bridge
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
mcp version
```

## Testar no MCP Inspector

Com o ambiente virtual ativo, a partir da pasta interna `remote-ai-bridge`:

```powershell
mcp dev server/mcp_server.py
```

No Inspector, abra **Tools** e teste:

- `list` com `path` igual a `.`
- `read` com `path` igual a `teste.txt`
- `write` com `path` igual a `novo.txt` e um `content` qualquer
- `update` com `path` igual a `novo.txt` e um novo `content`
- `grep` com `query` igual a um texto presente no workspace

## Testes automatizados

```powershell
python -m unittest discover -s tests -v
```

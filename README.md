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

## Conectar ao OpenClaude

O OpenClaude se conecta ao servidor MCP por **stdio**: ele mesmo inicia o
processo Python, então não é preciso deixar nenhum servidor rodando antes.

Se o OpenClaude ainda não estiver instalado:

```powershell
npm install -g @gitlawb/openclaude@latest
openclaude --version
```

A partir da pasta interna `remote-ai-bridge`, com o `.venv` já criado e as
dependências instaladas, o caminho mais curto é rodar o script pronto, que
confere os caminhos, registra o servidor e roda as verificações:

```powershell
powershell -ExecutionPolicy Bypass -File .\conectar-openclaude.ps1
```

Ou registre manualmente, com caminhos absolutos:

```powershell
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$server = (Resolve-Path .\server\mcp_server.py).Path
openclaude mcp add --scope user remote-ai-bridge -- $python $server
openclaude mcp list
openclaude mcp doctor remote-ai-bridge
```

O resultado esperado é `remote-ai-bridge ... - ✓ Connected` e o doctor sem
problemas. Depois abra o OpenClaude, confira com `/mcp` e peça, por exemplo:
"Use a ferramenta list da remote-ai-bridge para listar o workspace e depois
leia o teste.txt com a ferramenta read."

O arquivo `remote-ai-bridge/openclaude.mcp.json.example` mostra o formato da
configuração gerada, caso prefira editar o JSON manualmente. Para remover o
registro: `openclaude mcp remove remote-ai-bridge -s user`.

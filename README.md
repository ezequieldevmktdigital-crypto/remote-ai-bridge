# remote-ai-bridge

Servidor em Python para acesso controlado aos arquivos da pasta
`remote-ai-bridge/workspace`.

## Estado atual

- API REST com FastAPI em `remote-ai-bridge/server/main.py`.
- Servidor MCP em `remote-ai-bridge/server/mcp_server.py`.
- Ferramentas MCP registradas: `list`, `read`, `write`, `update`, `grep`,
  `bash` e `screen_session`/`screen_capture`/`screen_click`/`screen_type`/
  `screen_key`. Escrita (`write`/`update`) só na pasta `workspace`; pastas
  extras configuradas pelo usuário são somente de leitura. `bash` executa
  um comando (PowerShell no Windows) somente depois da aprovação prévia
  do usuário para aquele comando exato — não é execução livre. Captura de
  tela, clique e digitação só funcionam dentro de uma sessão de tela
  aprovada pelo usuário, de até 30 minutos, com registro das ações em
  `screen_actions.log` (sem o conteúdo digitado). Com a aprovação local
  ligada (`REMOTE_AI_BRIDGE_LOCAL_APPROVAL=1`), o servidor impõe essa
  aprovação: cada `bash` e cada abertura de sessão de tela mostram um
  popup no PC com a ação exata e só prosseguem após o clique em Aprovar;
  negar, fechar a janela, expirar o tempo
  (`REMOTE_AI_BRIDGE_APPROVAL_TIMEOUT_SECONDS`, padrão 60) ou falhar a
  interface nega a ação. Não há allowlist nesta versão. As decisões são
  registradas em `workspace/approval_actions.log` com o hash SHA-256 do
  comando, nunca o comando em texto puro.
- Passo 5 concluído: OpenClaude conectado por stdio.
- Passo 6 concluído: Streamable HTTP em `server/http_server.py` com
  autenticação Bearer obrigatória e padrão seguro em `127.0.0.1`, testado
  no PC do usuário e alcançado por outra máquina da mesma tailnet
  (`401` sem token). Não exponha o servidor na internet pública.
- Passo 7 preparado em `docs/passo-7-connector-muse.md`: Connector do
  Muse via HTTPS privado do Tailscale (`tailscale serve`), sem funnel.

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

## Passo 6: Streamable HTTP, autenticação e Tailscale

O servidor HTTP MCP fica em `remote-ai-bridge/server/http_server.py`, na rota
`/mcp`. Ele **não inicia sem token**: defina `REMOTE_AI_BRIDGE_TOKEN` com um
segredo aleatório de pelo menos 32 caracteres. Gere um assim e guarde fora do
repositório (o `.env` já está no `.gitignore`; veja `.env.example`):

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
$env:REMOTE_AI_BRIDGE_TOKEN = "<cole o segredo gerado>"
```

Teste primeiro só na própria máquina. O padrão é `127.0.0.1:8765`:

```powershell
.\.venv\Scripts\python.exe -m server.http_server
```

O cliente MCP HTTP precisa enviar o cabeçalho
`Authorization: Bearer <segredo>`. Sem token ou com token errado, a resposta é
`401`. As rotas REST `/files/*` usam o mesmo token e, sem token configurado
no servidor, respondem `503` em vez de abrir os arquivos. Falhas de
autenticação são limitadas: após 10 falhas em 5 minutos, novas tentativas
recebem `429` por 5 minutos (mesmo com o token correto), e um acerto limpa o
contador. Os limites podem ser ajustados com
`REMOTE_AI_BRIDGE_AUTH_MAX_FAILURES`, `REMOTE_AI_BRIDGE_AUTH_WINDOW_SECONDS`
e `REMOTE_AI_BRIDGE_AUTH_LOCKOUT_SECONDS`. Para a segunda fechadura além
do token, ative a aprovação local com
`REMOTE_AI_BRIDGE_LOCAL_APPROVAL=1` no ambiente do servidor (por exemplo
no `.env` lido pelo script de inicialização): `bash` e abertura de sessão
de tela passam a exigir o clique em Aprovar num popup no PC, mesmo para
quem já tem token e acesso à tailnet.

Para testar pelo Tailscale, com o Tailscale instalado e logado nas duas
máquinas, pegue o IP da máquina servidora e escute só nele:

```powershell
tailscale ip -4
$env:REMOTE_AI_BRIDGE_HOST = "<IP 100.x mostrado acima>"
.\.venv\Scripts\python.exe -m server.http_server
```

Da outra máquina da mesma tailnet, o endereço MCP será
`http://<IP 100.x>:8765/mcp`, sempre com o cabeçalho Bearer. O tráfego entre
as máquinas vai cifrado pelo Tailscale; mesmo assim, mantenha o token secreto
e não use `0.0.0.0`, port forwarding ou exposição pública. Se usar o nome
MagicDNS da máquina no cliente, autorize esse host em
`REMOTE_AI_BRIDGE_ALLOWED_HOSTS`.

## Passo 7: Connector para o Muse

O plano completo está em `docs/passo-7-connector-muse.md`. Resumo: o Muse
só entrega a credencial salva em `https://` para um nome DNS registrado na
porta `443`, então a bridge deve ficar em `127.0.0.1` e ser publicada
somente dentro da tailnet com `tailscale serve`, usando o nome MagicDNS
completo do PC e o token Bearer cadastrado pelo fluxo seguro. Não use
`tailscale funnel`, que publica na internet pública.

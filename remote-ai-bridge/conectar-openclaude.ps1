# remote-ai-bridge - Passo 5 no seu computador (Windows/PowerShell)
# Rode a partir da pasta interna do projeto: ...\remote-ai-bridge\remote-ai-bridge
# O que faz: confere o Python do .venv, registra a bridge no OpenClaude (stdio)
# e roda as verificacoes. Nao expoe nada na rede.

$ErrorActionPreference = "Stop"

function Falhar($msg) {
  Write-Host ""
  Write-Host "Parou aqui: $msg" -ForegroundColor Red
  Write-Host "Me manda essa mensagem no chat que eu destravo com voce."
  exit 1
}

# 1) Python do ambiente virtual
$pythonRel = ".\.venv\Scripts\python.exe"
if (-not (Test-Path $pythonRel)) {
  Falhar "nao achei .\.venv\Scripts\python.exe. Crie o ambiente e instale as dependencias primeiro: python -m venv .venv ; .\.venv\Scripts\pip install -r requirements.txt"
}
$python = (Resolve-Path $pythonRel).Path

# 2) Servidor MCP
$serverRel = ".\server\mcp_server.py"
if (-not (Test-Path $serverRel)) {
  Falhar "nao achei .\server\mcp_server.py. Voce esta na pasta interna remote-ai-bridge? Rode git pull na raiz do repo antes."
}
$server = (Resolve-Path $serverRel).Path

# 3) OpenClaude instalado?
$openclaude = Get-Command openclaude -ErrorAction SilentlyContinue
if (-not $openclaude) {
  Falhar "openclaude nao encontrado no PATH. Instale com: npm install -g @gitlawb/openclaude@latest"
}

Write-Host "Python : $python"
Write-Host "Server : $server"
Write-Host ""

# 4) Registrar e verificar (remove registro anterior para poder rodar de novo)
# Na primeira execucao nao existe registro anterior e o "remove" falha;
# isso e esperado e nao pode parar o script. No PowerShell 5.1, com
# ErrorActionPreference=Stop, o erro do comando nativo vira excecao mesmo
# com 2>$null, entao relaxamos so nesta chamada e restauramos em seguida.
$preferenciaAnterior = $ErrorActionPreference
$ErrorActionPreference = "Continue"
openclaude mcp remove remote-ai-bridge -s user 2>$null | Out-Null
$ErrorActionPreference = $preferenciaAnterior

openclaude mcp add --scope user remote-ai-bridge -- $python $server
if ($LASTEXITCODE -ne 0) { Falhar "o registro falhou (codigo $LASTEXITCODE)." }

Write-Host ""
openclaude mcp list
if ($LASTEXITCODE -ne 0) { Falhar "a listagem falhou (codigo $LASTEXITCODE)." }
Write-Host ""
openclaude mcp doctor remote-ai-bridge
if ($LASTEXITCODE -ne 0) { Falhar "o doctor falhou (codigo $LASTEXITCODE)." }

Write-Host ""
Write-Host "Se apareceu 'Connected' e o doctor sem avisos, abra o OpenClaude e peca:" -ForegroundColor Green
Write-Host '  "Use a ferramenta list da remote-ai-bridge para listar o workspace e depois leia o teste.txt com a ferramenta read."'

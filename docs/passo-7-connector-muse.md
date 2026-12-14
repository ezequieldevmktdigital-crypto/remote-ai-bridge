# Passo 7: Connector para o Muse

Objetivo: permitir que o Muse chame as ferramentas MCP da
`remote-ai-bridge` (`list`, `read`, `write`, `update` e `grep`) de forma
autenticada, sem expor o servidor na internet pública.

## O que já está comprovado

- Servidor MCP por Streamable HTTP em `/mcp`, com token Bearer obrigatório.
- Teste local no PC: 11 testes automatizados passaram; sem token a resposta
  foi `401` e com token foi `200`.
- Teste real pelo Tailscale: outra máquina da mesma tailnet alcançou o
  servidor no endereço privado do PC e recebeu `401` sem token.
- O servidor de teste foi encerrado depois da verificação.

## Requisitos do lado do Muse

Para um Connector personalizado, o Muse só entrega a credencial salva em
requisições `https://` para um nome DNS registrado, na porta `443`. Ele não
entrega a credencial para endereço IP nem para `http://`.

Portanto, o caminho é:

1. Nome MagicDNS completo do PC, no formato
   `<maquina>.<tailnet>.ts.net`.
2. `tailscale serve` publicando HTTPS **somente dentro da tailnet** e
   fazendo proxy para a bridge escutando em `127.0.0.1`.
3. Token Bearer persistente guardado fora do repositório e cadastrado no
   Muse pelo fluxo seguro de credencial, nunca no chat nem em arquivo
   versionado.

Não usar `tailscale funnel`: ele publica na internet pública.

## Pendências antes de conectar

- [ ] Confirmar/ativar MagicDNS no console admin do Tailscale, página DNS.
- [ ] Ativar HTTPS Certificates na mesma página. Atenção: os nomes das
      máquinas e o nome DNS da tailnet passam a aparecer em registros
      públicos de transparência de certificados.
- [ ] Obter o nome MagicDNS completo do PC e confirmar que ele resolve.
- [ ] Gerar um token persistente forte e guardá-lo em `.env` local
      (ignorado pelo Git) ou em cofre de senhas.
- [ ] Subir a bridge em `127.0.0.1:8765` com
      `REMOTE_AI_BRIDGE_ALLOWED_HOSTS` contendo o nome MagicDNS.
- [ ] Publicar com `tailscale serve` em HTTPS 443 dentro da tailnet.
- [ ] Cadastrar a credencial no Muse pelo fluxo seguro, com host igual ao
      nome MagicDNS e autenticação Bearer.
- [ ] Criar o cliente do Connector permitindo somente as ferramentas
      revisadas: `list`, `read`, `write`, `update` e `grep`.
- [ ] Testar primeiro uma leitura inofensiva (`list` em `.` e `read` em
      `teste.txt`) e só depois qualquer escrita.

## Comandos previstos no PC

A partir da pasta interna `remote-ai-bridge`, com o token já definido no
ambiente da sessão ou carregado do `.env` local:

```powershell
$env:REMOTE_AI_BRIDGE_HOST = "127.0.0.1"
$env:REMOTE_AI_BRIDGE_PORT = "8765"
$env:REMOTE_AI_BRIDGE_ALLOWED_HOSTS = "<maquina>.<tailnet>.ts.net"
.\.venv\Scripts\python.exe -m server.http_server
```

Em outro terminal:

```powershell
tailscale serve --bg --https=443 http://127.0.0.1:8765
tailscale serve status
```

O endereço MCP esperado é:

```text
https://<maquina>.<tailnet>.ts.net/mcp
```

Para desfazer a publicação privada:

```powershell
tailscale serve --https=443 off
```

## Limites de segurança

- Ferramentas permitidas: somente `list`, `read`, `write`, `update` e
  `grep`, todas restritas à pasta `workspace`.
- Sem ferramenta `bash`/shell nesta etapa.
- Sem `0.0.0.0`, sem port forwarding e sem `tailscale funnel`.
- Token fora do repositório, com rotação se houver suspeita de vazamento.
- Escrita (`write`/`update`) só com autorização do usuário para a ação
  concreta; leitura é o teste inicial.
- Se o PC estiver desligado, dormindo ou fora da tailnet, o Connector
  simplesmente não alcança a bridge.

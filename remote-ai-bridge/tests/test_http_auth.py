import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from server.auth import TOKEN_ENV, AuthConfigError, bearer_authorized
from server.http_server import create_app, load_config
from server.main import app as rest_app

TOKEN = "token-de-teste-com-mais-de-32-caracteres"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


class HttpAuthTest(unittest.TestCase):
    def test_token_obrigatorio_e_forte(self):
        with self.assertRaises(AuthConfigError):
            load_config({})
        with self.assertRaises(AuthConfigError):
            load_config({TOKEN_ENV: "curto"})

    def test_padrao_e_loopback(self):
        config = load_config({TOKEN_ENV: TOKEN})
        self.assertEqual(config.host, "127.0.0.1")
        self.assertEqual(config.port, 8765)
        self.assertIn("localhost:*", config.allowed_hosts)

    def test_todas_interfaces_exige_allowed_hosts(self):
        with self.assertRaises(AuthConfigError):
            load_config(
                {TOKEN_ENV: TOKEN, "REMOTE_AI_BRIDGE_HOST": "0.0.0.0"}
            )

    def test_bearer_authorized(self):
        self.assertTrue(bearer_authorized(f"Bearer {TOKEN}", TOKEN))
        self.assertTrue(bearer_authorized(f"bearer {TOKEN}", TOKEN))
        self.assertFalse(bearer_authorized(f"Bearer {TOKEN}x", TOKEN))
        self.assertFalse(bearer_authorized(TOKEN, TOKEN))
        self.assertFalse(bearer_authorized(None, TOKEN))

    def test_mcp_http_exige_token(self):
        config = load_config(
            {
                TOKEN_ENV: TOKEN,
                "REMOTE_AI_BRIDGE_ALLOWED_HOSTS": "testserver",
            }
        )
        initialize = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "teste", "version": "1.0"},
            },
        }
        accept = {"Accept": "application/json, text/event-stream"}
        with TestClient(create_app(config)) as client:
            sem_token = client.post("/mcp", json=initialize, headers=accept)
            token_errado = client.post(
                "/mcp",
                json=initialize,
                headers={**accept, "Authorization": "Bearer errado"},
            )
            com_token = client.post(
                "/mcp", json=initialize, headers={**accept, **AUTH}
            )

        self.assertEqual(sem_token.status_code, 401)
        self.assertEqual(token_errado.status_code, 401)
        self.assertEqual(com_token.status_code, 200)
        server_info = com_token.json()["result"]["serverInfo"]
        self.assertEqual(server_info["name"], "remote-ai-bridge")

    def test_rest_falha_fechado_sem_token_configurado(self):
        with patch.dict(os.environ, {}, clear=True):
            with TestClient(rest_app) as client:
                resposta = client.get("/files/list", params={"path": "."})
                saude = client.get("/health")

        self.assertEqual(resposta.status_code, 503)
        self.assertEqual(saude.status_code, 200)

    def test_rest_exige_e_aceita_token(self):
        with patch.dict(os.environ, {TOKEN_ENV: TOKEN}, clear=True):
            with TestClient(rest_app) as client:
                sem_token = client.get("/files/list", params={"path": "."})
                com_token = client.get(
                    "/files/list", params={"path": "."}, headers=AUTH
                )

        self.assertEqual(sem_token.status_code, 401)
        self.assertEqual(com_token.status_code, 200)
        nomes = {item["name"] for item in com_token.json()["items"]}
        self.assertIn("teste.txt", nomes)


if __name__ == "__main__":
    unittest.main()

from pathlib import Path
import unittest
import uuid

from mcp import Client

from server.mcp_server import mcp

WORKSPACE = Path(__file__).resolve().parent.parent / "workspace"


class McpServerTest(unittest.IsolatedAsyncioTestCase):
    async def test_registra_as_onze_ferramentas(self):
        async with Client(mcp) as client:
            result = await client.list_tools()

        tools = {tool.name: tool for tool in result.tools}
        self.assertEqual(
            set(tools),
            {
                "list", "read", "write", "update", "grep", "bash",
                "screen_session", "screen_capture", "screen_click",
                "screen_type", "screen_key",
            },
        )
        for name in ("list", "read", "grep"):
            self.assertTrue(tools[name].annotations.read_only_hint)
        self.assertFalse(tools["write"].annotations.read_only_hint)
        self.assertFalse(tools["write"].annotations.destructive_hint)
        self.assertFalse(tools["update"].annotations.read_only_hint)
        self.assertTrue(tools["update"].annotations.destructive_hint)
        self.assertFalse(tools["bash"].annotations.read_only_hint)
        self.assertTrue(tools["bash"].annotations.destructive_hint)
        self.assertTrue(tools["screen_capture"].annotations.read_only_hint)
        self.assertTrue(tools["screen_click"].annotations.destructive_hint)
        self.assertTrue(tools["screen_type"].annotations.destructive_hint)
        for name, tool in tools.items():
            if name != "bash" and not name.startswith("screen_"):
                self.assertFalse(tool.annotations.open_world_hint)

    async def test_list_e_read_no_workspace(self):
        async with Client(mcp) as client:
            listed = await client.call_tool("list", {"path": "."})
            read = await client.call_tool("read", {"path": "teste.txt"})

        self.assertFalse(listed.is_error)
        names = {item["name"] for item in listed.structured_content["items"]}
        self.assertIn("teste.txt", names)

        self.assertFalse(read.is_error)
        self.assertIn(
            "Remote AI Bridge funcionando!",
            read.structured_content["content"],
        )

    async def test_write_update_e_grep(self):
        name = f"teste-mcp-{uuid.uuid4().hex}.txt"
        target = WORKSPACE / name
        try:
            async with Client(mcp) as client:
                created = await client.call_tool(
                    "write",
                    {"path": name, "content": "primeira linha\n"},
                )
                repeated = await client.call_tool(
                    "write",
                    {"path": name, "content": "não deve sobrescrever\n"},
                )
                updated = await client.call_tool(
                    "update",
                    {"path": name, "content": "conteúdo atualizado\n"},
                )
                found = await client.call_tool(
                    "grep", {"query": "ATUALIZADO", "path": "."}
                )
                read = await client.call_tool("read", {"path": name})
        finally:
            target.unlink(missing_ok=True)

        self.assertFalse(created.is_error)
        self.assertTrue(created.structured_content["success"])
        self.assertTrue(repeated.is_error)
        self.assertFalse(updated.is_error)
        self.assertFalse(found.is_error)
        matches = [
            item
            for item in found.structured_content["results"]
            if item["file"] == name
        ]
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["line"], 1)
        self.assertEqual(
            read.structured_content["content"], "conteúdo atualizado\n"
        )

    async def test_bloqueia_saida_do_workspace(self):
        async with Client(mcp) as client:
            read = await client.call_tool(
                "read", {"path": "../server/main.py"}
            )
            write = await client.call_tool(
                "write",
                {"path": "../fora.txt", "content": "bloqueado"},
            )
            update = await client.call_tool(
                "update",
                {"path": "../server/main.py", "content": "bloqueado"},
            )
            grep = await client.call_tool(
                "grep", {"query": "FastAPI", "path": ".."}
            )

        self.assertTrue(read.is_error)
        self.assertTrue(write.is_error)
        self.assertTrue(update.is_error)
        self.assertTrue(grep.is_error)
        self.assertFalse((WORKSPACE.parent / "fora.txt").exists())


if __name__ == "__main__":
    unittest.main()

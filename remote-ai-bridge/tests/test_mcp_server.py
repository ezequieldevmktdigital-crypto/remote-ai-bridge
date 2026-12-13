import unittest

from mcp import Client

from server.mcp_server import mcp


class McpServerTest(unittest.IsolatedAsyncioTestCase):
    async def test_registra_somente_list_e_read(self):
        async with Client(mcp) as client:
            result = await client.list_tools()

        self.assertEqual({tool.name for tool in result.tools}, {"list", "read"})
        for tool in result.tools:
            self.assertTrue(tool.annotations.read_only_hint)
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

    async def test_read_bloqueia_saida_do_workspace(self):
        async with Client(mcp) as client:
            result = await client.call_tool(
                "read", {"path": "../server/main.py"}
            )

        self.assertTrue(result.is_error)


if __name__ == "__main__":
    unittest.main()

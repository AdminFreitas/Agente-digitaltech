import asyncio
import sys
import unittest
from pathlib import Path

from mcp.client import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

import mcp_server


class DigitalTechMCPServerTests(unittest.TestCase):
    def test_server_registers_only_read_only_research_tools(self):
        tools = asyncio.run(mcp_server.mcp.list_tools())
        names = {tool.name for tool in tools}

        self.assertEqual(mcp_server.mcp.name, "digitaltech-research")
        self.assertEqual(
            names,
            {
                "listar_noticias_recentes",
                "extrair_conteudo_publico",
                "gerar_briefing_editorial",
            },
        )
        self.assertFalse(any("publicar" in name for name in names))


class MCPStdioIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_official_stdio_client_initializes_and_lists_tools(self):
        project_root = Path(__file__).resolve().parents[1]
        params = StdioServerParameters(
            command=sys.executable,
            args=["mcp_server.py"],
            cwd=str(project_root),
        )

        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()

        names = {tool.name for tool in result.tools}
        self.assertEqual(
            names,
            {
                "listar_noticias_recentes",
                "extrair_conteudo_publico",
                "gerar_briefing_editorial",
            },
        )


if __name__ == "__main__":
    unittest.main()

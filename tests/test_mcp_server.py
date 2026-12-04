import asyncio
import unittest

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


if __name__ == "__main__":
    unittest.main()

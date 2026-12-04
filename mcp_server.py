"""MCP local e somente leitura para pesquisa editorial do DigitalTech."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from agents import pesquisador
from services.source_extractor import extrair_conteudo_fonte


mcp = MCPServer("digitaltech-research")


@mcp.tool()
def listar_noticias_recentes(max_itens: int = 8) -> list[dict]:
    """Lista candidatos recentes dos feeds RSS já configurados. Não publica."""
    limite = max(1, min(int(max_itens), 10))
    return pesquisador.pesquisar_noticias(max_itens=limite)


@mcp.tool()
def extrair_conteudo_publico(url: str) -> dict:
    """Extrai texto e metadados de URL pública, com proteções contra SSRF."""
    return extrair_conteudo_fonte(url)


@mcp.tool()
def gerar_briefing_editorial(tema: str, categoria: str = "Tecnologia") -> dict:
    """Gera um briefing editorial estruturado, sem criar nem publicar artigo."""
    tema = str(tema or "").strip()
    categoria = str(categoria or "Tecnologia").strip()
    if not tema or len(tema) > 300:
        raise ValueError("Informe um tema entre 1 e 300 caracteres.")
    if len(categoria) > 80:
        raise ValueError("A categoria deve ter no máximo 80 caracteres.")
    return pesquisador.pesquisar_tema(tema=tema, categoria=categoria)


if __name__ == "__main__":
    mcp.run(transport="stdio")

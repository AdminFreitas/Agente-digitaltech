"""Modelos de dados (Pydantic) do Agente Vendedor.

Tres contratos:
- OfertaCatalogo: o que e PERMITIDO vender (catalogo fechado).
- DecisaoLLM: o que o modelo de IA pode responder (Structured Output).
- OfertaArtigo: o que e gravado no banco (coluna JSONB).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Destino = Literal["whatsapp", "formulario_orcamento", "link_afiliado", "nenhum"]
Origem = Literal["llm_ollama", "fallback_keywords", "nenhum"]


class OfertaCatalogo(BaseModel):
    """Item do catalogo fechado. Se nao esta aqui, a IA nao pode oferecer."""

    id: str = Field(min_length=3, max_length=64)
    tipo: Literal["servico", "afiliado"]
    ativo: bool = True
    categoria: str
    descricao_para_ia: str
    keywords: list[str] = Field(default_factory=list)
    titulo_padrao: str
    texto_padrao: str
    texto_botao_padrao: str
    destino_padrao: Literal["whatsapp", "formulario_orcamento", "link_afiliado"]
    url_formulario: str = ""
    url_afiliado: str = ""
    mensagem_whatsapp_padrao: str = ""


class DecisaoLLM(BaseModel):
    """Molde de resposta exigido do Ollama.

    Sem max_length de proposito: se o modelo passar do limite, o codigo
    TRUNCA o texto em vez de descartar a decisao inteira.
    """

    oferta_id: str = Field(
        description="ID exato de uma oferta do catalogo, ou 'nenhum'."
    )
    titulo_cta: str = Field(default="", description="Chamada curta, max 75 chars.")
    texto_cta: str = Field(default="", description="Uma frase, max 160 chars.")
    texto_botao: str = Field(default="", description="Texto do botao, max 35 chars.")
    destino_preferido: Literal[
        "whatsapp", "formulario_orcamento", "link_afiliado"
    ] = "whatsapp"
    mensagem_whatsapp: str = Field(
        default="", description="Mensagem pronta citando o tema do artigo."
    )
    justificativa: str = Field(default="", description="Motivo curto da escolha.")


class OfertaArtigo(BaseModel):
    """Objeto final, validado, pronto para a coluna oferta_contextual (JSONB)."""

    oferta_id: str
    tipo: Literal["servico", "afiliado", "nenhum"]
    categoria: str
    titulo_cta: str
    texto_cta: str
    texto_botao: str
    cta_url: str
    destino: Destino
    aviso_afiliado: bool
    origem_decisao: Origem
    slug_artigo: str
    justificativa: str
    gerado_em: str

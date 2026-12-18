# Agente Vendedor Contextual

Etapa 4.5 do pipeline: le o artigo, escolhe **uma oferta de um catalogo fechado**
e grava o CTA estruturado na coluna `oferta_contextual` (JSONB).

- **Catalogo fechado**: a IA so escolhe IDs de `vendedor/ofertas_digitaltech.json`.
- **Structured Output**: Ollama responde num JSON Schema gerado pelo Pydantic.
- **Fallback deterministico**: sem Ollama, escolhe por palavras-chave (publicacao nunca trava).
- **URL nunca vem da IA**: links saem do catalogo e do `.env`.

## Uso
```python
from vendedor import selecionar_oferta
oferta = selecionar_oferta(titulo, conteudo, slug, usar_llm=True)
```
## Testes
`python -m pytest -v`

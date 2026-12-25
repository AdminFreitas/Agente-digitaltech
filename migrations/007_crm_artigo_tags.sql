-- Relacionamento de tags para artigos do CRM.
-- Notícias já usam noticia_tags; esta tabela completa a mesma estrutura para artigos.
CREATE TABLE IF NOT EXISTS public.artigo_tags (
    artigo_id integer NOT NULL REFERENCES public.artigos(id) ON DELETE CASCADE,
    tag_id integer NOT NULL REFERENCES public.tags(id) ON DELETE CASCADE,
    CONSTRAINT artigo_tags_pkey PRIMARY KEY (artigo_id, tag_id)
);
CREATE INDEX IF NOT EXISTS idx_artigo_tags_tag_id ON public.artigo_tags(tag_id);

"""
artigo_repository.py — Acesso ao banco de dados para artigos

Grava e consulta artigos direto na tabela `artigos` do Neon (o mesmo banco
que o site DigitalTech lê).

Alterações nesta versão (rodada de integração com o painel):
  - COLUNAS_ATUALIZAVEIS ganhou categoria_id, conteudo_md, conteudo_html e
    tempo_leitura -- antes, uma edição de conteúdo ou categoria feita pelo
    painel era aceita pela API mas descartada silenciosamente aqui dentro,
    porque essas colunas não estavam na allowlist.
  - atualizar() agora recalcula conteudo_html e tempo_leitura sempre que
    conteudo_md é enviado, do mesmo jeito que criar() já fazia.
"""

import json
import os
import re
import unicodedata
import markdown
from sqlalchemy.orm import Session
from sqlalchemy import text

AUTOR_ID_AGENTE = int(os.getenv("AGENTE_AUTOR_ID", "2"))

# Colunas que atualizar() aceita alterar. Uma allowlist explícita evita que
# um payload malicioso injete nomes de coluna arbitrários na query (SQL
# Injection [Injeção de SQL] por nome de coluna, não só por valor).
COLUNAS_ATUALIZAVEIS = {
    "titulo", "slug", "resumo", "status", "categoria_id",
    "conteudo_md", "conteudo_html", "tempo_leitura",
    "imagem_url", "imagem_autor", "imagem_link",
    "imagem_fonte", "imagem_query", "imagem_alt",
    "meta_title", "meta_description", "subtitulo", "fontes", "evidencias", "editoria_destaque",
}


def _calcular_tempo_leitura(texto_markdown: str) -> int:
    palavras = len(texto_markdown.split())
    return max(1, round(palavras / 200))


def _renderizar_markdown(conteudo_markdown: str) -> str:
    """Renderiza Markdown com suporte a blocos de código e tabelas."""
    return markdown.markdown(
        conteudo_markdown or "",
        extensions=["fenced_code", "tables", "sane_lists"],
    )


class ArtigoRepository:
    def __init__(self, db: Session):
        self.db = db

    @staticmethod
    def _exigir_capa_para_publicacao(imagem_url: str | None) -> None:
        """Barreira central: nenhum artigo pode transicionar para publicado sem capa."""
        if not isinstance(imagem_url, str) or not imagem_url.strip():
            raise ValueError(
                "Artigo sem capa válida: publicação bloqueada no repositório."
            )

    @staticmethod
    def _normalizar_categoria(valor: str) -> str:
        """Normaliza acentos, caixa e pontuação para comparar categorias."""
        texto = unicodedata.normalize("NFKD", (valor or "").strip().lower())
        texto = "".join(
            caractere for caractere in texto
            if not unicodedata.combining(caractere)
        )
        return " ".join(re.findall(r"[a-z0-9]+", texto))

    def buscar_categoria_id(self, nome_categoria: str) -> int | None:
        """Resolve nome ou slug sem depender de acentuação idêntica."""
        alvo = self._normalizar_categoria(nome_categoria)
        if not alvo:
            return None

        # A lista de categorias é pequena; comparar em Python evita exigir
        # a extensão PostgreSQL unaccent e funciona em qualquer instalação.
        categorias = self.db.execute(
            text("SELECT id, nome, slug FROM categorias WHERE ativo = true")
        ).fetchall()

        for categoria in categorias:
            nome_normalizado = self._normalizar_categoria(categoria.nome)
            slug_normalizado = self._normalizar_categoria(
                (categoria.slug or "").replace("-", " ")
            )
            if alvo in (nome_normalizado, slug_normalizado):
                return categoria.id

        # Permite pequenas diferenças de escrita sem escolher uma categoria
        # arbitrária quando a correspondência for fraca.
        tokens_alvo = set(alvo.split())
        melhor_id = None
        melhor_score = 0.0
        for categoria in categorias:
            nome_normalizado = self._normalizar_categoria(categoria.nome)
            tokens_categoria = set(nome_normalizado.split())
            if not tokens_alvo or not tokens_categoria:
                continue
            score = len(tokens_alvo & tokens_categoria) / len(
                tokens_alvo | tokens_categoria
            )
            if score > melhor_score:
                melhor_id = categoria.id
                melhor_score = score

        return melhor_id if melhor_score >= 0.5 else None


    def buscar_subcategoria_investigacao(self, slug: str) -> dict | None:
        """Resolve somente uma subcategoria ativa, pelo slug exato e sob a raiz investigativa."""
        if not isinstance(slug, str) or not slug.strip():
            return None
        resultado = self.db.execute(
            text("""
                SELECT c.id, c.nome, c.slug
                FROM categorias c
                JOIN categorias p ON p.id = c.parent_id
                WHERE c.slug = :slug
                  AND c.ativo = true
                  AND p.slug = 'investigacao-digital'
                  AND p.ativo = true
                LIMIT 1
            """),
            {"slug": slug.strip()},
        ).fetchone()
        if not resultado:
            return None
        return {"id": resultado.id, "nome": resultado.nome, "slug": resultado.slug}

    def salvar_investigacao(
        self,
        *,
        slug: str,
        titulo: str,
        categoria_id: int,
        resumo: str,
        conteudo_markdown: str,
        subtitulo: str | None,
        fontes: list[dict],
        evidencias: list[dict],
        editoria_destaque: bool,
        imagem_url: str,
        imagem_alt: str,
        imagem_autor: str | None = None,
        imagem_link: str | None = None,
        imagem_fonte: str | None = None,
        imagem_query: str | None = None,
        meta_title: str | None = None,
        meta_description: str | None = None,
        automatic_run_id: int | None = None,
        tags: list[str] | None = None,
    ) -> dict:
        """Insere uma investigação nova; colisões de slug são rejeitadas sem sobrescrever conteúdo."""
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", str(slug or "")):
            raise ValueError("slug_investigacao_invalido")
        obrigatorios = {
            "titulo": titulo,
            "resumo": resumo,
            "conteudo_markdown": conteudo_markdown,
            "imagem_url": imagem_url,
            "imagem_alt": imagem_alt,
        }
        if any(not isinstance(valor, str) or not valor.strip() for valor in obrigatorios.values()):
            raise ValueError("campos_obrigatorios_investigacao_ausentes")
        if not isinstance(fontes, list) or not fontes or not isinstance(evidencias, list) or not evidencias:
            raise ValueError("fontes_ou_evidencias_ausentes")
        if not all(isinstance(item, dict) for item in fontes + evidencias):
            raise ValueError("estrutura_fontes_ou_evidencias_invalida")

        try:
            resultado = self.db.execute(
                text("""
                    INSERT INTO artigos (
                        titulo, slug, resumo, conteudo_md, conteudo_html,
                        categoria_id, autor_id, status, tempo_leitura,
                        imagem_url, imagem_autor, imagem_link,
                        imagem_fonte, imagem_query, imagem_alt,
                        meta_title, meta_description, subtitulo,
                        fontes, evidencias, editoria_destaque, data_publicacao
                    ) VALUES (
                        :titulo, :slug, :resumo, :conteudo_md, :conteudo_html,
                        :categoria_id, :autor_id, 'rascunho', :tempo_leitura,
                        :imagem_url, :imagem_autor, :imagem_link,
                        :imagem_fonte, :imagem_query, :imagem_alt,
                        :meta_title, :meta_description, :subtitulo,
                        CAST(:fontes AS jsonb), CAST(:evidencias AS jsonb),
                        :editoria_destaque, NOW()
                    )
                    RETURNING id, status
                """),
                {
                    "titulo": titulo.strip(),
                    "slug": slug,
                    "resumo": resumo.strip(),
                    "conteudo_md": conteudo_markdown,
                    "conteudo_html": _renderizar_markdown(conteudo_markdown),
                    "categoria_id": categoria_id,
                    "autor_id": AUTOR_ID_AGENTE,
                    "tempo_leitura": _calcular_tempo_leitura(conteudo_markdown),
                    "imagem_url": imagem_url,
                    "imagem_autor": imagem_autor,
                    "imagem_link": imagem_link,
                    "imagem_fonte": imagem_fonte,
                    "imagem_query": imagem_query,
                    "imagem_alt": imagem_alt,
                    "meta_title": meta_title,
                    "meta_description": meta_description,
                    "subtitulo": subtitulo,
                    "fontes": json.dumps(fontes, ensure_ascii=False),
                    "evidencias": json.dumps(evidencias, ensure_ascii=False),
                    "editoria_destaque": bool(editoria_destaque),
                },
            )
        except Exception:
            self.db.rollback()
            raise

        row = resultado.fetchone()
        try:
            # Quando tags são fornecidas, artigo, relacionamento e journal compartilham a transação.
            if tags is not None:
                nomes_tags = []
                vistos_tags = set()
                for valor in tags:
                    nome = str(valor or "").strip()[:80]
                    chave = nome.casefold()
                    if nome and chave not in vistos_tags:
                        vistos_tags.add(chave)
                        nomes_tags.append(nome)

                self.db.execute(
                    text("DELETE FROM artigo_tags WHERE artigo_id=:id"),
                    {"id": row.id},
                )
                for nome in nomes_tags:
                    slug_tag = unicodedata.normalize("NFKD", nome.lower())
                    slug_tag = "".join(
                        caractere for caractere in slug_tag
                        if not unicodedata.combining(caractere)
                    )
                    slug_tag = re.sub(r"[^a-z0-9]+", "-", slug_tag).strip("-")
                    if not slug_tag:
                        continue
                    tag_id = self.db.execute(
                        text("""
                            INSERT INTO tags (nome, slug)
                            VALUES (:nome, :slug)
                            ON CONFLICT (slug) DO UPDATE SET nome=EXCLUDED.nome
                            RETURNING id
                        """),
                        {"nome": nome, "slug": slug_tag},
                    ).scalar_one()
                    self.db.execute(
                        text("""
                            INSERT INTO artigo_tags (artigo_id, tag_id)
                            VALUES (:artigo_id, :tag_id)
                            ON CONFLICT DO NOTHING
                        """),
                        {"artigo_id": row.id, "tag_id": tag_id},
                    )

            if automatic_run_id is not None:
                vinculo = self.db.execute(
                    text("""UPDATE automatic_publication_runs
                    SET content_id=:content_id, status='processing',
                        attempts=GREATEST(attempts, 1),
                        lease_until=NOW() + INTERVAL '60 minutes',
                        updated_at=NOW()
                    WHERE id=:run_id AND content_type='investigacao'
                      AND status='pending' AND content_id IS NULL"""),
                    {"content_id": row.id, "run_id": automatic_run_id},
                )
                if vinculo.rowcount != 1:
                    raise RuntimeError("journal_investigacao_nao_vinculado; persistência cancelada.")
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return {"id": row.id, "status": row.status}

    def buscar_categoria_nome(self, categoria_id: int) -> str | None:
        """Busca o nome de uma categoria pelo ID -- usado para montar o
        front matter do Markdown publicado no GitHub e para normalizar
        a saída da API (o painel espera `categoria` como texto)."""
        resultado = self.db.execute(
            text("SELECT nome FROM categorias WHERE id = :id"),
            {"id": categoria_id},
        ).fetchone()
        return resultado[0] if resultado else None

    def criar(
        self,
        slug: str,
        titulo: str,
        categoria_id: int,
        resumo: str,
        conteudo_markdown: str,
        status: str = "rascunho",
        imagem_url: str | None = None,
        imagem_autor: str | None = None,
        imagem_link: str | None = None,
        meta_title: str | None = None,
        meta_description: str | None = None,
        imagem_fonte: str | None = None,
        imagem_query: str | None = None,
        imagem_alt: str | None = None,
        automatic_run_id: int | None = None,
    ) -> int:
        """Salva um novo artigo. Retorna o ID gerado."""
        if status == "publicado":
            self._exigir_capa_para_publicacao(imagem_url)
        conteudo_html = _renderizar_markdown(conteudo_markdown)
        tempo_leitura = _calcular_tempo_leitura(conteudo_markdown)

        resultado = self.db.execute(
            text("""
                INSERT INTO artigos (
                    titulo, slug, resumo, conteudo_md, conteudo_html,
                    categoria_id, autor_id, status, tempo_leitura,
                    imagem_url, imagem_autor, imagem_link,
                    imagem_fonte, imagem_query, imagem_alt,
                    meta_title, meta_description,
                    data_publicacao
                ) VALUES (
                    :titulo, :slug, :resumo, :conteudo_md, :conteudo_html,
                    :categoria_id, :autor_id, :status, :tempo_leitura,
                    :imagem_url, :imagem_autor, :imagem_link,
                    :imagem_fonte, :imagem_query, :imagem_alt,
                    :meta_title, :meta_description,
                    NOW()
                )
                RETURNING id
            """),
            {
                "titulo": titulo,
                "slug": slug,
                "resumo": resumo,
                "conteudo_md": conteudo_markdown,
                "conteudo_html": conteudo_html,
                "categoria_id": categoria_id,
                "autor_id": AUTOR_ID_AGENTE,
                "status": status,
                "tempo_leitura": tempo_leitura,
                "imagem_url": imagem_url,
                "imagem_autor": imagem_autor,
                "imagem_link": imagem_link,
                "imagem_fonte": imagem_fonte,
                "imagem_query": imagem_query,
                "imagem_alt": imagem_alt,
                "meta_title": meta_title,
                "meta_description": meta_description,
            },
        )
        artigo_id = resultado.fetchone()[0]
        if automatic_run_id is not None:
            vinculo = self.db.execute(
                text("""UPDATE automatic_publication_runs
                    SET content_id=:content_id, status='processing',
                        attempts=GREATEST(attempts, 1),
                        lease_until=NOW() + INTERVAL '60 minutes',
                        updated_at=NOW()
                    WHERE id=:run_id AND content_type='artigo'
                      AND status='pending' AND content_id IS NULL"""),
                {"content_id": artigo_id, "run_id": automatic_run_id},
            )
            if vinculo.rowcount != 1:
                raise RuntimeError("journal_artigo_nao_vinculado; persistência cancelada.")
        self.db.commit()
        return artigo_id

    def atualizar(self, artigo_id: int, dados: dict) -> None:
        """Atualiza campos de um artigo existente.

        `dados` é um dict {coluna: valor}. Só colunas em
        COLUNAS_ATUALIZAVEIS são aceitas -- qualquer outra chave é ignorada
        silenciosamente por segurança (evita SQL Injection por nome de
        coluna vindo de um payload externo).

        Se `conteudo_md` estiver presente, `conteudo_html` e
        `tempo_leitura` são recalculados automaticamente (mesma lógica de
        criar()), para não deixar o HTML publicado e o tempo de leitura
        dessincronizados do markdown editado no painel.
        """
        dados = dict(dados)
        if dados.get("conteudo_md") is not None:
            dados["conteudo_html"] = _renderizar_markdown(dados["conteudo_md"])
            dados["tempo_leitura"] = _calcular_tempo_leitura(dados["conteudo_md"])

        campos_validos = {k: v for k, v in dados.items() if k in COLUNAS_ATUALIZAVEIS}
        if not campos_validos:
            return

        if "status" in campos_validos or "imagem_url" in campos_validos:
            registro = self.db.execute(
                text("SELECT status, imagem_url FROM artigos WHERE id = :id"),
                {"id": artigo_id},
            ).fetchone()
            if not registro:
                raise ValueError(f"Artigo {artigo_id} não encontrado no banco.")
            status_final = campos_validos.get("status", registro[0])
            imagem_final = campos_validos.get("imagem_url", registro[1])
            if status_final == "publicado":
                self._exigir_capa_para_publicacao(imagem_final)

        set_clause = ", ".join(f"{campo} = :{campo}" for campo in campos_validos)
        campos_validos["id"] = artigo_id

        self.db.execute(
            text(f"UPDATE artigos SET {set_clause}, atualizado_em = NOW() WHERE id = :id"),
            campos_validos,
        )
        self.db.commit()

    def excluir(self, artigo_id: int) -> None:
        """Remove um artigo do banco."""
        self.db.execute(
            text("DELETE FROM artigos WHERE id = :id"),
            {"id": artigo_id},
        )
        self.db.commit()

    def publicar(self, artigo_id: int) -> None:
        """Muda o status de um artigo existente para 'publicado'.

        Mantido como atalho semântico -- equivalente a
        atualizar(artigo_id, {"status": "publicado"}), mas mais legível
        onde só o status importa (ex.: pipeline de geração automática).
        """
        registro = self.db.execute(
            text("SELECT imagem_url FROM artigos WHERE id = :id"),
            {"id": artigo_id},
        ).fetchone()
        if not registro:
            raise ValueError(f"Artigo {artigo_id} não encontrado no banco.")
        self._exigir_capa_para_publicacao(registro[0])

        self.db.execute(
            text("UPDATE artigos SET status = 'publicado', atualizado_em = NOW() WHERE id = :id"),
            {"id": artigo_id},
        )
        self.db.commit()

    def buscar_por_id(self, artigo_id: int):
        return self.db.execute(
            text("SELECT * FROM artigos WHERE id = :id"), {"id": artigo_id}
        ).fetchone()

    def buscar_por_slug(self, slug: str):
        return self.db.execute(
            text("SELECT * FROM artigos WHERE slug = :slug"), {"slug": slug}
        ).fetchone()

    def imagem_ja_utilizada(self, imagem_url: str) -> bool:
        """Evita repetir a mesma capa entre artigos e notícias já armazenados."""
        if not imagem_url:
            return False
        return bool(self.db.execute(text("""
            SELECT 1 FROM artigos WHERE imagem_url = :url
            UNION ALL
            SELECT 1 FROM noticias WHERE imagem_url = :url
            LIMIT 1
        """), {"url": imagem_url}).first())

    def listar_titulos_recentes(self, limite: int = 100) -> list[str]:
        """Retorna títulos recentes para deduplicação editorial antes da geração."""
        linhas = self.db.execute(
            text("SELECT titulo FROM artigos ORDER BY criado_em DESC LIMIT :limite"),
            {"limite": limite},
        ).fetchall()
        return [linha.titulo for linha in linhas]

    def listar_catalogo_publicado_para_links(self, limite: int = 200) -> list[dict]:
        """Retorna somente artigos publicados para descoberta de links internos."""
        linhas = self.db.execute(
            text("""
                SELECT a.slug, a.titulo, a.resumo, c.nome AS categoria
                FROM artigos a
                LEFT JOIN categorias c ON c.id = a.categoria_id
                WHERE a.status = 'publicado'
                ORDER BY COALESCE(a.data_publicacao, a.criado_em) DESC
                LIMIT :limite
            """),
            {'limite': max(1, min(int(limite), 500))},
        ).fetchall()
        return [{'slug': linha.slug, 'titulo': linha.titulo, 'resumo': linha.resumo, 'categoria': linha.categoria} for linha in linhas]
    def listar_todos(self, limite: int = 50):
        return self.db.execute(
            text("""
                SELECT a.id, a.slug, a.titulo, a.resumo, a.imagem_url,
                       c.nome AS categoria, a.status,
                       a.data_publicacao, a.criado_em AS created_at
                FROM artigos a
                LEFT JOIN categorias c ON c.id = a.categoria_id
                ORDER BY a.criado_em DESC LIMIT :limite
            """),
            {"limite": limite},
        ).fetchall()

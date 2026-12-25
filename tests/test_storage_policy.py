from repositories.artigo_repository import ArtigoRepository


class _Resultado:
    def fetchone(self):
        return (41,)


class _SessaoFake:
    def __init__(self):
        self.params = None
        self.commits = 0

    def execute(self, statement, params=None):
        self.params = params or {}
        return _Resultado()

    def commit(self):
        self.commits += 1

    def rollback(self):
        raise AssertionError("rollback inesperado")


def test_criar_artigo_armazena_markdown_e_nao_duplica_html():
    db = _SessaoFake()
    markdown = "# Conteúdo canônico\n\nTexto do artigo."

    artigo_id = ArtigoRepository(db).criar(
        slug="conteudo-canonico",
        titulo="Conteúdo canônico",
        categoria_id=1,
        resumo="Resumo do artigo",
        conteudo_markdown=markdown,
        status="rascunho",
    )

    assert artigo_id == 41
    assert db.params["conteudo_md"] == markdown
    assert db.params["conteudo_html"] == ""
    assert db.commits == 1


def test_atualizar_artigo_limpa_html_legado_ao_alterar_markdown():
    db = _SessaoFake()
    markdown = "# Versão atualizada\n\nNovo conteúdo."

    ArtigoRepository(db).atualizar(41, {"conteudo_md": markdown})

    assert db.params["conteudo_md"] == markdown
    assert db.params["conteudo_html"] == ""
    assert db.params["tempo_leitura"] >= 1
    assert db.commits == 1

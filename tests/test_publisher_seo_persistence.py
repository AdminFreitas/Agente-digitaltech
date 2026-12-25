from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, patch

from agents import publisher


def _artigo():
    return {
        "titulo": "Título editorial original",
        "titulo_seo": "Título SEO otimizado",
        "meta_description": "Descrição SEO persistida corretamente.",
        "slug": "titulo-editorial-original",
        "categoria": "Tecnologia",
        "excerpt": "Resumo editorial.",
        "conteudo_markdown": "# Título editorial original\\n\\nConteúdo.",
    }


def _imagem():
    return {
        "imagem_url": "https://cdn.digitaltech.digital/capa.jpg",
        "imagem_autor": "DigitalTech",
        "imagem_link": None,
        "imagem_fonte": "Imagem validada",
        "imagem_query": "capa tecnológica",
        "imagem_alt": "Capa sobre tecnologia",
    }


@patch("agents.publisher.ArtigoRepository")
def test_salvar_artigo_persiste_titulo_editorial_e_metadados_seo(repo_class):
    repo = repo_class.return_value
    repo.buscar_categoria_id.return_value = 3
    repo.criar.return_value = 42

    artigo_id = publisher.salvar_artigo(MagicMock(), _artigo(), _imagem())

    assert artigo_id == 42
    kwargs = repo.criar.call_args.kwargs
    assert kwargs["titulo"] == "Título editorial original"
    assert kwargs["meta_title"] == "Título SEO otimizado"
    assert kwargs["meta_description"] == "Descrição SEO persistida corretamente."
    assert kwargs["resumo"] == "Resumo editorial."


@patch("agents.publisher.publicar_no_github")
@patch("agents.publisher.ArtigoRepository")
def test_publicar_reconstrui_titulo_seo_a_partir_de_meta_title(repo_class, publicar_github):
    repo = repo_class.return_value
    repo.buscar_por_id.return_value = SimpleNamespace(
        id=42,
        status="rascunho",
        imagem_url="https://cdn.digitaltech.digital/capa.jpg",
        slug="titulo-editorial-original",
        titulo="Título editorial original",
        categoria_id=3,
        resumo="Resumo editorial.",
        conteudo_md="# Título editorial original\\n\\nConteúdo.",
        tempo_leitura=2,
        data_publicacao=None,
        meta_title="Título SEO otimizado",
        meta_description="Descrição SEO persistida corretamente.",
        imagem_alt="Capa sobre tecnologia",
        imagem_fonte="Imagem validada",
        imagem_query="capa tecnológica",
        imagem_autor="DigitalTech",
        imagem_link=None,
    )
    repo.buscar_categoria_nome.return_value = "Tecnologia"
    publicar_github.return_value = {
        "github_url": "https://github.com/AdminFreitas/digitaltech",
        "blog_url": "https://digitaltech.digital/artigos/titulo-editorial-original",
    }
    social = ModuleType("social.social_service")
    social.distribuir_artigo_publicado = lambda artigo_id: {"ok": True}

    with patch.dict("sys.modules", {"social.social_service": social}):
        publisher.publicar(MagicMock(), 42)

    artigo_publicado = publicar_github.call_args.args[0]
    assert artigo_publicado["titulo"] == "Título editorial original"
    assert artigo_publicado["titulo_seo"] == "Título SEO otimizado"
    assert artigo_publicado["meta_description"] == "Descrição SEO persistida corretamente."

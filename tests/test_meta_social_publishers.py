"""Testes unitários do contrato Meta; não fazem chamadas reais à API."""
from unittest.mock import Mock, patch
import pytest

from social.meta_publisher import (
    publicar_facebook, publicar_instagram,
    ResultadoPublicacaoIndeterminado, MetaAPIError,
)


@patch("social.meta_publisher._validar_imagem_publica")
@patch("social.meta_publisher._post")
def test_facebook_sucesso(mock_post, _):
    mock_post.return_value = {"id": "page_123", "post_id": "page_123"}
    with patch("social.meta_publisher.FACEBOOK_ACCESS_TOKEN", "token"), \
         patch("social.meta_publisher.FACEBOOK_PAGE_ID", "page"):
        result = publicar_facebook("Título", "https://site/artigo", "Resumo",
                                   "https://cdn.site/capa.jpg")
    assert result["post_id"] == "page_123"
    assert "Leia no DigitalTech" in result["texto"]


@patch("social.meta_publisher.requests.get")
@patch("social.meta_publisher._validar_imagem_publica")
@patch("social.meta_publisher._post")
def test_instagram_container_e_publish(mock_post, _, mock_get):
    mock_post.side_effect = [{"id": "container_1"}, {"id": "media_2"}]
    mock_get.return_value = Mock(ok=False)
    with patch("social.meta_publisher.INSTAGRAM_ACCESS_TOKEN", "token"), \
         patch("social.meta_publisher.INSTAGRAM_BUSINESS_ACCOUNT_ID", "ig"):
        result = publicar_instagram("Título", "https://site/artigo", "Resumo",
                                    "https://cdn.site/capa.jpg", "Capa do artigo")
    assert result["post_id"] == "media_2"
    assert mock_post.call_count == 2


@patch("social.meta_publisher.requests.post")
def test_timeout_resultado_indeterminado(mock_post):
    import requests
    mock_post.side_effect = requests.Timeout("timeout")
    from social.meta_publisher import _post
    with pytest.raises(ResultadoPublicacaoIndeterminado):
        _post("https://graph.facebook.com/v27.0/page/photos", "token", {}, "Facebook")


@patch("social.meta_publisher._validar_imagem_publica")
@patch("social.meta_publisher.requests.post")
def test_token_invalido_retorna_erro_401(mock_request, _):
    response = Mock(status_code=401)
    response.json.return_value = {"error": {"message": "Invalid OAuth access token"}}
    mock_request.return_value = response
    with patch("social.meta_publisher.FACEBOOK_ACCESS_TOKEN", "token"), \
         patch("social.meta_publisher.FACEBOOK_PAGE_ID", "page"):
        with pytest.raises(MetaAPIError) as exc:
            publicar_facebook("Título", "https://site/artigo", "Resumo",
                              "https://cdn.site/capa.jpg")
    assert exc.value.status_code == 401

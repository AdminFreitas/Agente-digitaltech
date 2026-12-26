"""Regressões dos publishers Meta usados especificamente pelo Radar Tech."""
from unittest.mock import Mock, patch

from social.radar_publishers import publicar_facebook, publicar_instagram


def _response(status_code=200, payload=None):
    response = Mock()
    response.status_code = status_code
    response.text = ""
    response.headers = {}
    response.json.return_value = payload or {}
    return response


def _update():
    return {
        "title": "Atualização Radar",
        "resumo": "Resumo factual com evidências verificadas.",
        "descricao": "Detalhes da atualização.",
        "topic": "tecnologia",
        "url": "https://digitaltech.digital/radar-tech/10",
        "imagem_url": "https://cdn.example.com/radar.jpg",
        "imagem_alt": "Imagem da atualização",
    }


def test_facebook_usa_meta_graph_base_url_sem_repetir_versao():
    requests = Mock()
    requests.post.return_value = _response(payload={"id": "123_456"})

    with (
        patch("social.facebook.config.FACEBOOK_ACCESS_TOKEN", "token"),
        patch("social.facebook.config.FACEBOOK_PAGE_ID", "123"),
        patch(
            "social.facebook.config.FACEBOOK_API_BASE_URL",
            "https://graph.facebook.com/v27.0",
        ),
    ):
        result = publicar_facebook(_update(), requests_module=requests)

    url = requests.post.call_args.args[0]
    assert url == "https://graph.facebook.com/v27.0/123/feed"
    assert result["external_id"] == "123_456"
    assert result["external_url"] == "https://www.facebook.com/123/posts/456"


def test_instagram_usa_meta_graph_base_url_sem_repetir_versao():
    requests = Mock()
    requests.post.side_effect = [
        _response(payload={"id": "container-1"}),
        _response(payload={"id": "media-2"}),
    ]
    requests.get.side_effect = [
        _response(payload={"status_code": "FINISHED"}),
        _response(payload={"permalink": "https://www.instagram.com/p/abc123/"}),
    ]

    with (
        patch("social.instagram.config.INSTAGRAM_ACCESS_TOKEN", "token"),
        patch("social.instagram.config.INSTAGRAM_BUSINESS_ACCOUNT_ID", "ig-123"),
        patch(
            "social.instagram.config.INSTAGRAM_API_BASE_URL",
            "https://graph.facebook.com/v27.0",
        ),
        patch("social.radar_publishers.time.sleep"),
    ):
        result = publicar_instagram(_update(), requests_module=requests)

    urls = [call.args[0] for call in requests.post.call_args_list]
    assert urls == [
        "https://graph.facebook.com/v27.0/ig-123/media",
        "https://graph.facebook.com/v27.0/ig-123/media_publish",
    ]
    assert requests.get.call_args_list[0].args[0] == (
        "https://graph.facebook.com/v27.0/container-1"
    )
    assert result["external_id"] == "media-2"
    assert result["external_url"] == "https://www.instagram.com/p/abc123/"

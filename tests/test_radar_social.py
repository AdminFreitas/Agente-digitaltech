from unittest.mock import Mock, patch

import pytest
import requests

from social.radar_content import adaptar_atualizacao
from social.radar_publishers import ResultadoPublicacaoIndeterminado, publicar_linkedin


@pytest.fixture
def update():
    return {
        "title": "Novas ferramentas abertas",
        "resumo": "O sinal foi observado em fontes técnicas independentes.",
        "descricao": "Descrição preservada.",
        "classificacao": "tendencia_identificada",
        "topic": "developer tools",
        "url": "https://digitaltech.digital/radar-tech/1",
        "imagem_url": "https://cdn.example.test/radar.png",
        "imagem_alt": "Painel de ferramenta tecnológica",
    }


def test_adapta_texto_linkedin_com_link_publico(update):
    result = adaptar_atualizacao(update, "linkedin")

    assert "Novas ferramentas abertas" in result["texto"]
    assert update["url"] in result["texto"]
    assert result["url"] == update["url"]


def test_linkedin_exige_imagem_antes_de_tentar_upload_ou_post(update):
    update["imagem_url"] = ""
    fake = Mock()

    with (
        patch("social.linkedin.config.LINKEDIN_ACCESS_TOKEN", "token"),
        patch("social.linkedin.config.LINKEDIN_PERSON_URN", "urn:li:person:1"),
        patch("social.linkedin.publisher._fazer_upload_imagem") as upload,
    ):
        with pytest.raises(ValueError, match="sem imagem"):
            publicar_linkedin(update, requests_module=fake)

    upload.assert_not_called()
    fake.post.assert_not_called()


def test_linkedin_publica_com_imagem_nativa_e_alt_text(update):
    fake = Mock()
    fake.post.return_value = Mock(
        status_code=201,
        headers={"x-restli-id": "urn:li:share:42"},
        json=Mock(return_value={"id": "urn:li:share:42"}),
    )

    with (
        patch("social.linkedin.config.LINKEDIN_ACCESS_TOKEN", "token"),
        patch("social.linkedin.config.LINKEDIN_PERSON_URN", "urn:li:person:1"),
        patch("social.linkedin.config.LINKEDIN_API_BASE_URL", "https://api.linkedin.com"),
        patch("social.linkedin.publisher._fazer_upload_imagem", return_value="urn:li:image:123") as upload,
        patch("social.linkedin.publisher._headers", return_value={"Authorization": "Bearer token"}),
    ):
        result = publicar_linkedin(update, requests_module=fake)

    upload.assert_called_once_with(update["imagem_url"])
    assert result["image_urn"] == "urn:li:image:123"
    assert result["external_id"] == "urn:li:share:42"
    assert result["external_url"].endswith("urn:li:share:42")
    payload = fake.post.call_args.kwargs["json"]
    assert payload["content"]["media"]["id"] == "urn:li:image:123"
    assert payload["content"]["media"]["altText"] == update["imagem_alt"]


def test_linkedin_timeout_apos_envio_e_resultado_indeterminado(update):
    fake = Mock()
    fake.post.side_effect = requests.Timeout("timeout")

    with (
        patch("social.linkedin.config.LINKEDIN_ACCESS_TOKEN", "token"),
        patch("social.linkedin.config.LINKEDIN_PERSON_URN", "urn:li:person:1"),
        patch("social.linkedin.config.LINKEDIN_API_BASE_URL", "https://api.linkedin.com"),
        patch("social.linkedin.publisher._fazer_upload_imagem", return_value="urn:li:image:123"),
        patch("social.linkedin.publisher._headers", return_value={"Authorization": "Bearer token"}),
    ):
        with pytest.raises(ResultadoPublicacaoIndeterminado):
            publicar_linkedin(update, requests_module=fake)

    fake.post.assert_called_once()

import io
import unittest
from unittest.mock import patch

from PIL import Image

from services import capa_original_service as capas


def png_bytes(width=900, height=500):
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), "navy").save(buffer, format="PNG")
    return buffer.getvalue()


class CapaOriginalServiceTests(unittest.TestCase):
    def test_gemini_image_api_is_disabled_without_explicit_opt_in(self):
        with patch.dict("os.environ", {"GEMINI_IMAGE_ENABLED": "false"}):
            with self.assertRaisesRegex(RuntimeError, "Geração de imagem paga desabilitada"):
                capas._gerar_com_gemini("Título", "Tema", "Categoria")

    def test_gera_valida_e_armazena_capa_original(self):
        with (
            patch.object(capas, "_gerar_com_gemini", return_value=png_bytes()),
            patch.object(capas, "publicar_imagem_capa", return_value="https://digitaltech.digital/images/covers/guia-python.jpg") as upload,
            patch.object(capas, "_verificar_capa_publicada"),
            patch.object(capas, "registrar_evento_imagem"),
            patch.object(capas, "_validar_adequacao_tematica", return_value={"relevante": True, "justificativa": "correspondente"}) as visual,
            patch.object(capas, "buscar_imagem_capa") as licensed,
        ):
            result = capas.criar_capa_artigo(
                "guia-python", "Guia de Python", "Python backend", "Programação"
            )

        self.assertEqual(
            result["imagem_url"],
            "https://digitaltech.digital/images/covers/guia-python.jpg",
        )
        self.assertIn("gerada por IA", result["imagem_fonte"])
        self.assertIn("Guia de Python", result["imagem_alt"])
        self.assertEqual(upload.call_args.args[0], "guia-python")
        self.assertEqual(upload.call_args.args[2], "jpg")
        with Image.open(io.BytesIO(upload.call_args.args[1])) as saved:
            self.assertEqual(saved.size, (1200, 630))
            self.assertEqual(saved.format, "JPEG")
        visual.assert_called_once()
        licensed.assert_not_called()

    def test_falha_na_adequacao_tematica_bloqueia_ou_tenta_fallback(self):
        with (
            patch.object(capas, "_gerar_com_gemini", return_value=png_bytes()),
            patch.object(capas, "_validar_adequacao_tematica", side_effect=ValueError("imagem fora do tema")),
            patch.object(capas, "buscar_imagem_capa", return_value=None),
            patch.object(capas, "registrar_evento_imagem"),
        ):
            with self.assertRaisesRegex(RuntimeError, "não será salvo nem publicado sem imagem"):
                capas.criar_capa_artigo(
                    "guia-python", "Guia de Python", "Python backend", "Programação"
                )

    def test_falha_na_ia_usa_imagem_licenciada_e_preserva_arquivo(self):
        original = png_bytes()
        licensed = {
            "imagem_url": "https://commons.wikimedia.org/image.png",
            "imagem_fonte": "Wikimedia Commons — licença CC BY 4.0",
            "imagem_autor": "Autora",
            "imagem_link": "https://commons.wikimedia.org/wiki/File:Example.png",
            "imagem_query": "Python",
            "imagem_alt": "Código Python em um monitor",
        }
        with (
            patch.object(capas, "_gerar_com_gemini", side_effect=RuntimeError("limite do provedor")),
            patch.object(capas, "buscar_imagem_capa", return_value=licensed),
            patch.object(capas, "_baixar_original", return_value=(original, "image/png")),
            patch.object(capas, "publicar_imagem_capa", return_value="https://digitaltech.digital/images/covers/guia-python.png") as upload,
            patch.object(capas, "_verificar_capa_publicada"),
            patch.object(capas, "registrar_evento_imagem"),
        ):
            result = capas.criar_capa_artigo(
                "guia-python", "Guia de Python", "Python backend", "Programação"
            )

        self.assertEqual(result["imagem_url"], "https://digitaltech.digital/images/covers/guia-python.png")
        self.assertEqual(result["imagem_fonte"], licensed["imagem_fonte"])
        self.assertEqual(upload.call_args.args[1], original)
        self.assertEqual(upload.call_args.args[2], "png")

    def test_verifica_disponibilidade_publica_antes_de_continuar(self):
        class Response:
            def __init__(self, status, content_type):
                self.status_code = status
                self.headers = {"Content-Type": content_type}

        with (
            patch.object(capas.httpx, "get", side_effect=[
                Response(404, "text/html"),
                Response(200, "image/jpeg"),
            ]) as get,
            patch.object(capas.time, "sleep") as sleep,
        ):
            capas._verificar_capa_publicada(
                "https://digitaltech.digital/images/covers/guia-python.jpg",
                tentativas=2,
                intervalo=1,
            )

        self.assertEqual(get.call_count, 2)
        sleep.assert_called_once_with(1)

    def test_bloqueia_artigo_se_capa_nao_ficar_publica(self):
        with (
            patch.object(capas.httpx, "get", return_value=type(
                "Response", (), {"status_code": 404, "headers": {"Content-Type": "text/html"}}
            )()),
            patch.object(capas.time, "sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "ainda não está acessível"):
                capas._verificar_capa_publicada(
                    "https://digitaltech.digital/images/covers/guia-python.jpg",
                    tentativas=2,
                    intervalo=1,
                )

    def test_falha_de_ia_e_busca_bloqueia_artigo_sem_capa(self):
        with (
            patch.object(capas, "_gerar_com_gemini", side_effect=RuntimeError("sem acesso")),
            patch.object(capas, "buscar_imagem_capa", return_value=None),
            patch.object(capas, "registrar_evento_imagem"),
        ):
            with self.assertRaisesRegex(RuntimeError, "não será salvo nem publicado sem imagem"):
                capas.criar_capa_artigo(
                    "guia-python", "Guia de Python", "Python backend", "Programação"
                )

    def test_imagem_licenciada_webp_e_rejeitada_sem_transformacao(self):
        buffer = io.BytesIO()
        Image.new("RGB", (900, 500), "navy").save(buffer, format="WEBP")
        with self.assertRaisesRegex(ValueError, "não suportado"):
            capas._validar_original_licenciada(buffer.getvalue(), "image/webp")


if __name__ == "__main__":
    unittest.main()

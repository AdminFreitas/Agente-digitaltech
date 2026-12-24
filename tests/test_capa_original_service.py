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
    def test_gera_capa_original_local_sem_api_externa(self):
        result = capas._gerar_capa_local(
            "Monitoramento de logs com Grafana Loki",
            "Kubernetes e observabilidade",
            "DevOps",
        )
        with Image.open(io.BytesIO(result)) as image:
            self.assertEqual(image.size, (1200, 630))
            self.assertEqual(image.format, "JPEG")
        self.assertLessEqual(len(result), capas.MAX_IMAGE_BYTES)

    def test_cria_e_armazena_capa_local_sem_chamar_provedor_pago(self):
        with (
            patch.object(capas, "publicar_imagem_capa", return_value="https://digitaltech.digital/images/covers/guia-python.jpg") as upload,
            patch.object(capas, "_verificar_capa_publicada"),
            patch.object(capas, "registrar_evento_imagem"),
            patch.object(capas, "buscar_imagem_capa") as licensed,
        ):
            result = capas.criar_capa_artigo(
                "guia-python", "Guia de Python", "Python backend", "Programação"
            )

        self.assertEqual(result["imagem_url"], "https://digitaltech.digital/images/covers/guia-python.jpg")
        self.assertIn("localmente", result["imagem_fonte"])
        self.assertIn("Guia de Python", result["imagem_alt"])
        self.assertEqual(upload.call_args.args[0], "guia-python")
        self.assertEqual(upload.call_args.args[2], "jpg")
        with Image.open(io.BytesIO(upload.call_args.args[1])) as saved:
            self.assertEqual(saved.size, (1200, 630))
            self.assertEqual(saved.format, "JPEG")
        licensed.assert_not_called()

    def test_falha_na_geracao_local_usa_imagem_licenciada_e_preserva_arquivo(self):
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
            patch.object(capas, "_gerar_capa_local", side_effect=RuntimeError("falha local")),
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

    def test_aguarda_deploy_vercel_lento_por_mais_de_vinte_minutos(self):
        class Response:
            def __init__(self, status, content_type):
                self.status_code = status
                self.headers = {"Content-Type": content_type}

        respostas = [Response(404, "text/html") for _ in range(70)]
        respostas.append(Response(200, "image/jpeg"))
        with (
            patch.object(capas.httpx, "get", side_effect=respostas) as get,
            patch.object(capas.time, "sleep") as sleep,
        ):
            capas._verificar_capa_publicada(
                "https://digitaltech.digital/images/covers/guia-python.jpg"
            )

        self.assertEqual(get.call_count, 71)
        self.assertEqual(sleep.call_count, 70)
        self.assertEqual(sleep.call_args.args[0], 20)
        self.assertEqual(get.call_args_list[0].kwargs["params"], {"_dt_verify": 0})
        self.assertEqual(get.call_args_list[-1].kwargs["params"], {"_dt_verify": 70})
        self.assertEqual(
            get.call_args_list[0].kwargs["headers"]["Cache-Control"],
            "no-cache",
        )

    def test_bloqueia_artigo_se_capa_nao_ficar_publica(self):
        response = type(
            "Response", (),
            {"status_code": 404, "headers": {"Content-Type": "text/html"}},
        )()
        with (
            patch.object(capas.httpx, "get", return_value=response),
            patch.object(capas.time, "sleep"),
        ):
            with self.assertRaisesRegex(RuntimeError, "ainda não está acessível"):
                capas._verificar_capa_publicada(
                    "https://digitaltech.digital/images/covers/guia-python.jpg",
                    tentativas=2,
                    intervalo=1,
                )

    def test_bloqueia_artigo_quando_geracao_e_busca_licenciada_falham(self):
        with (
            patch.object(capas, "_gerar_capa_local", side_effect=RuntimeError("falha local")),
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

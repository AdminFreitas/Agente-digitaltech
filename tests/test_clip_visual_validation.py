"""Testes determinísticos da classificação CLIP e dos estados de acesso."""
import io
import unittest
from unittest.mock import patch

import httpx
from PIL import Image

from services import clip_visual_validation as clip
from services import capa_original_service


def _imagem_teste(largura=400, altura=400):
    buffer = io.BytesIO()
    Image.new("RGB", (largura, altura), (35, 110, 160)).save(buffer, format="JPEG")
    return buffer.getvalue()


class RuntimeFake:
    def __init__(self, scores):
        self.scores = scores
        self.prompts = []

    def similarities(self, image_bytes, prompts):
        self.prompts = list(prompts)
        return self.scores


class ClipVisualValidationTests(unittest.TestCase):
    def test_relevant_image_is_approved_by_visual_similarity(self):
        runtime = RuntimeFake([0.31, 0.12, 0.10, 0.09, 0.08])
        result = clip.avaliar_imagem(
            _imagem_teste(),
            titulo="Como proteger servidores Linux contra ransomware",
            tema="Controles de segurança e resposta a incidentes",
            categoria="Cibersegurança",
            runtime=runtime,
        )
        self.assertEqual(result["status"], "aprovada")
        self.assertEqual(result["motivo"], "similaridade_visual_suficiente")
        self.assertGreaterEqual(result["score"], clip.MIN_ACCEPT_SCORE)
        self.assertEqual(len(runtime.prompts), 1 + len(clip.NEGATIVE_PROMPTS))
        self.assertIn("servidores Linux", runtime.prompts[0])

    def test_visually_incompatible_image_is_rejected(self):
        runtime = RuntimeFake([0.11, 0.28, 0.24, 0.13, 0.12])
        result = clip.avaliar_imagem(
            _imagem_teste(),
            titulo="Arquitetura de redes corporativas",
            tema="Segmentação e monitoramento de tráfego",
            categoria="Redes",
            runtime=runtime,
        )
        self.assertEqual(result["status"], "reprovada")
        self.assertEqual(result["motivo"], "imagem_visualmente_incompativel")

    def test_borderline_similarity_is_inconclusive_not_approved(self):
        runtime = RuntimeFake([0.20, 0.19, 0.17, 0.15, 0.14])
        result = clip.avaliar_imagem(
            _imagem_teste(),
            titulo="Autenticação resistente a phishing",
            tema="Passkeys e chaves criptográficas",
            categoria="Segurança",
            runtime=runtime,
        )
        self.assertEqual(result["status"], "inconclusiva")
        self.assertEqual(result["motivo"], "similaridade_na_zona_de_incerteza")

    def test_model_unavailable_never_approves_candidate(self):
        with patch.object(
            clip, "_obter_runtime", side_effect=clip.ClipUnavailable("download offline")
        ):
            result = clip.avaliar_imagem(
                _imagem_teste(),
                titulo="Banco de dados PostgreSQL",
                tema="Índices e consultas SQL",
                categoria="Dados",
            )
        self.assertEqual(result["status"], "modelo_indisponivel")
        self.assertNotEqual(result["status"], "aprovada")

    def test_invalid_image_bytes_are_rejected_before_model_inference(self):
        with patch.object(clip, "_obter_runtime") as get_runtime:
            result = clip.avaliar_imagem(
                b"<html>not an image</html>",
                titulo="Segurança de APIs",
                runtime=None,
            )
        self.assertEqual(result["status"], "imagem_invalida")
        get_runtime.assert_not_called()

    def test_too_small_image_is_invalid(self):
        result = clip.avaliar_imagem(
            _imagem_teste(120, 120),
            titulo="Segurança de APIs",
            runtime=RuntimeFake([0.31, 0.12, 0.10, 0.09, 0.08]),
        )
        self.assertEqual(result["status"], "imagem_invalida")
        self.assertEqual(result["motivo"], "dimensoes_minimas_nao_atendidas")

    def test_pure_score_classifier_has_an_explicit_inconclusive_band(self):
        self.assertEqual(
            clip.decidir_por_scores(0.20, [0.19, 0.17])["status"],
            "inconclusiva",
        )
        self.assertEqual(
            clip.decidir_por_scores(0.32, [0.12, 0.10])["status"],
            "aprovada",
        )
        self.assertEqual(
            clip.decidir_por_scores(0.10, [0.27, 0.20])["status"],
            "reprovada",
        )


class CandidateAccessClassificationTests(unittest.TestCase):
    def _http_error(self, status):
        request = httpx.Request("GET", "https://images.example/candidate.jpg")
        response = httpx.Response(status, request=request)
        return httpx.HTTPStatusError(
            f"HTTP {status}", request=request, response=response
        )

    def test_rate_limit_and_server_errors_are_temporary_access_failures(self):
        for status in (408, 429, 500, 502, 503, 504):
            with self.subTest(status=status):
                self.assertEqual(
                    capa_original_service._classificar_falha_candidato(
                        self._http_error(status)
                    ),
                    "falha_temporaria_acesso",
                )

    def test_forbidden_and_missing_resource_are_not_misclassified_as_bad_images(self):
        for status in (401, 403, 404, 410):
            with self.subTest(status=status):
                self.assertEqual(
                    capa_original_service._classificar_falha_candidato(
                        self._http_error(status)
                    ),
                    "acesso_negado_ou_recurso_ausente",
                )

    def test_corrupt_image_bytes_are_classified_as_invalid_image(self):
        self.assertEqual(
            capa_original_service._classificar_falha_candidato(
                ValueError("Bytes não formam uma imagem íntegra")
            ),
            "imagem_invalida_ou_nao_aceita",
        )

    def test_network_timeout_is_temporary_access_failure(self):
        request = httpx.Request("GET", "https://images.example/candidate.jpg")
        self.assertEqual(
            capa_original_service._classificar_falha_candidato(
                httpx.ReadTimeout("timeout", request=request)
            ),
            "falha_temporaria_acesso",
        )


if __name__ == "__main__":
    unittest.main()

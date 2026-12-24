import subprocess
import unittest
from unittest.mock import patch

from services.source_extractor import (
    SourceExtractionError,
    _extrair_com_obscura,
)


# O fallback deve operar sem stealth, proxy ou acesso a redes privadas.
@patch.dict("os.environ", {"OBSCURA_ENABLED": "true"})
class ObscuraFallbackTests(unittest.TestCase):
    @patch("services.source_extractor.subprocess.run")
    @patch("services.source_extractor.shutil.which", return_value="/usr/bin/obscura")
    @patch("services.source_extractor._validar_url_publica", return_value=("example.com", 443, ["93.184.216.34"]))
    def test_extrai_texto_publico_sem_modo_stealth(self, validar, which, run):
        run.return_value = subprocess.CompletedProcess(
            args=["obscura"],
            returncode=0,
            stdout="Conteúdo renderizado por JavaScript.",
            stderr="",
        )

        resultado = _extrair_com_obscura("https://example.com/article")

        self.assertTrue(resultado["fonte_extraida"])
        self.assertEqual(resultado["extrator"], "obscura")
        self.assertEqual(resultado["conteudo_fonte"], "Conteúdo renderizado por JavaScript.")
        args = run.call_args.args[0]
        self.assertNotIn("--stealth", args)
        self.assertNotIn("--proxy", args)
        self.assertNotIn("--allow-private-network", args)
        validar.assert_called_once()

    @patch("services.source_extractor.subprocess.run")
    @patch("services.source_extractor.shutil.which", return_value="/usr/bin/obscura")
    @patch(
        "services.source_extractor._validar_url_publica",
        side_effect=SourceExtractionError("destino_local_bloqueado"),
    )
    def test_nao_acessa_destino_privado(self, validar, which, run):
        with self.assertRaises(SourceExtractionError):
            _extrair_com_obscura("http://127.0.0.1/private")

        run.assert_not_called()

    @patch("services.source_extractor.subprocess.run")
    @patch("services.source_extractor.shutil.which", return_value=None)
    def test_obscura_ausente_preserva_fallback_opcional(self, which, run):
        self.assertIsNone(_extrair_com_obscura("https://example.com/article"))
        run.assert_not_called()

    @patch("services.source_extractor.subprocess.run")
    @patch("services.source_extractor.shutil.which", return_value="/usr/bin/obscura")
    @patch("services.source_extractor._validar_url_publica", return_value=("example.com", 443, ["93.184.216.34"]))
    def test_timeout_ou_saida_vazia_nao_cria_evidencia(self, validar, which, run):
        run.return_value = subprocess.CompletedProcess(
            args=["obscura"],
            returncode=1,
            stdout="",
            stderr="navigation failed",
        )

        self.assertIsNone(_extrair_com_obscura("https://example.com/article"))


if __name__ == "__main__":
    unittest.main()

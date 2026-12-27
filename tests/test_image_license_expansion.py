"""Regressões para ampliar licenças comerciais sem perder o crédito correto."""

import unittest
from unittest.mock import MagicMock, patch

from radar import images
from services import imagem_service


class ImageLicenseExpansionTests(unittest.TestCase):
    def test_commons_share_alike_and_no_derivatives_are_allowed(self):
        for license_name in ("CC BY-SA 4.0", "CC BY-ND 4.0"):
            normalized = images._licenca_commons(license_name)
            self.assertIn(normalized, {"by-sa", "by-nd"})
            self.assertIn(normalized, images.LICENCAS_PERMITIDAS)

    def test_openverse_commercial_search_includes_webp_and_no_derivatives(self):
        class Response:
            def raise_for_status(self):
                return None

            def json(self):
                return {"results": []}

        request = MagicMock(return_value=Response())
        with (
            patch.object(images, "_OPENVERSE_COOLDOWN_UNTIL", 0.0),
            patch.object(images, "_openverse_headers", return_value={}),
        ):
            images._consultar_openverse(
                "technology security",
                request,
                incluir_geral=False,
            )

        params = request.call_args.kwargs["params"]
        self.assertEqual(params["license_type"], "commercial")
        self.assertIn("webp", params["extension"])

    def test_editorial_credit_preserves_cc_license_variant(self):
        share_alike = imagem_service._fonte_imagem_para_coluna(
            "Wikimedia Commons", "by-sa"
        )
        no_derivatives = imagem_service._fonte_imagem_para_coluna(
            "Openverse: Wikimedia", "by-nd"
        )

        self.assertIn("CC BY-SA", share_alike)
        self.assertIn("CC BY-ND", no_derivatives)


if __name__ == "__main__":
    unittest.main()

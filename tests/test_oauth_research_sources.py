import unittest

from agents.pesquisador import (
    _fontes_primarias_tematicas,
    _fontes_secundarias_diretas_por_tema,
)
from services.source_reliability import classificar_confiabilidade


class OAuthResearchSourcesTests(unittest.TestCase):
    def test_oauth_and_pkce_topics_include_authoritative_primary_sources(self):
        fontes = _fontes_primarias_tematicas(
            "Como proteger APIs web com OAuth 2.0 e PKCE"
        )
        urls = {item["url"] for item in fontes}

        self.assertIn("https://www.rfc-editor.org/rfc/rfc7636.html", urls)
        self.assertIn("https://www.rfc-editor.org/rfc/rfc9700.html", urls)
        self.assertIn("https://www.rfc-editor.org/rfc/rfc10017.html", urls)
        self.assertIn(
            "https://cheatsheetseries.owasp.org/cheatsheets/OAuth2_Cheat_Sheet.html",
            urls,
        )

    def test_oauth_and_pkce_topics_include_two_independent_secondary_organizations(self):
        fontes = _fontes_secundarias_diretas_por_tema(
            "Como proteger APIs web com OAuth 2.0 e PKCE"
        )
        urls = {item["url"] for item in fontes}

        self.assertIn("https://curity.io/resources/learn/oauth-pkce/", urls)
        self.assertIn(
            "https://fusionauth.io/docs/authentication/oauth/authorization-code",
            urls,
        )
        self.assertEqual(
            classificar_confiabilidade("https://curity.io/resources/learn/oauth-pkce/")["nivel"],
            "media",
        )
        self.assertEqual(
            classificar_confiabilidade("https://fusionauth.io/docs/authentication/oauth/authorization-code")["nivel"],
            "media",
        )


if __name__ == "__main__":
    unittest.main()

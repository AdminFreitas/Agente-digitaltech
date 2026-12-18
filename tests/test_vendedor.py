import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from vendedor import agente, carregar_catalogo, selecionar_oferta
from vendedor.modelos import DecisaoLLM


class VendedorTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {
            "WHATSAPP_DIGITALTECH": "5511999990000",
            "SITE_BASE_URL": "https://exemplo.com",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()

    def test_catalogo_apenas_ofertas_ativas(self):
        ids = {o.id for o in carregar_catalogo()}
        self.assertIn("servico_banco_postgresql", ids)
        self.assertFalse(any(i.startswith("afiliado_") for i in ids))

    def test_afiliado_sem_https_e_ignorado(self):
        item = {
            "id": "afiliado_teste", "tipo": "afiliado", "ativo": True, "categoria": "x",
            "descricao_para_ia": "x", "keywords": ["notebook"], "titulo_padrao": "t",
            "texto_padrao": "t", "texto_botao_padrao": "b", "destino_padrao": "link_afiliado",
            "url_afiliado": "http://inseguro",
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalogo.json"
            path.write_text(json.dumps([item]), encoding="utf-8")
            self.assertEqual(carregar_catalogo(path), [])

    def test_keywords_postgresql(self):
        result = selecionar_oferta("Indices no PostgreSQL para consultas SQL lentas",
                                  "modelagem e jsonb", "indices-pg", usar_llm=False)
        self.assertEqual(result["oferta_id"], "servico_banco_postgresql")
        query = parse_qs(urlparse(result["cta_url"]).query)
        self.assertEqual(query["artigo"], ["indices-pg"])
        self.assertEqual(query["origem"], ["blog_cta"])

    def test_artigo_sem_aderencia_fica_sem_oferta(self):
        result = selecionar_oferta("Empresa realiza conferencia anual", "Evento de aniversario.",
                                  "conf", usar_llm=False)
        self.assertEqual(result["oferta_id"], "nenhum")
        self.assertEqual(result["cta_url"], "")

    def test_whatsapp_e_formulario(self):
        result = selecionar_oferta("Automatizar relatorios com Python", "script e api", "auto",
                                  usar_llm=False)
        self.assertEqual(result["destino"], "whatsapp")
        self.assertTrue(result["cta_url"].startswith("https://wa.me/"))
        with patch.dict(os.environ, {"WHATSAPP_DIGITALTECH": ""}):
            result = selecionar_oferta("Automatizar relatorios com Python", "script e api",
                                      "auto", usar_llm=False)
        self.assertEqual(result["destino"], "formulario_orcamento")

    def test_falha_llm_usa_fallback(self):
        with patch.object(agente.llm, "chamar_ollama", side_effect=TimeoutError("offline")):
            result = selecionar_oferta("Seguranca: phishing e vazamento de senha", "", "x")
        self.assertEqual(result["origem_decisao"], "fallback_keywords")
        self.assertEqual(result["oferta_id"], "servico_diagnostico_seguranca")

    def test_id_inventado_pelo_llm_usa_fallback(self):
        with patch.object(agente.llm, "chamar_ollama",
                          return_value=DecisaoLLM(oferta_id="oferta_inventada")):
            result = selecionar_oferta("PostgreSQL e SQL", "banco de dados", "x")
        self.assertEqual(result["oferta_id"], "servico_banco_postgresql")

    def test_resposta_llm_e_truncada_e_nao_injeta_url(self):
        decisao = DecisaoLLM(oferta_id="servico_automacao_python", titulo_cta="T" * 200,
                             destino_preferido="whatsapp",
                             mensagem_whatsapp="Clique em http://golpe.com agora")
        with patch.object(agente.llm, "chamar_ollama", return_value=decisao):
            result = selecionar_oferta("Python", "x", "py")
        self.assertLessEqual(len(result["titulo_cta"]), 75)
        self.assertNotIn("golpe", result["cta_url"])

    def test_llm_pode_recusar_oferta(self):
        with patch.object(agente.llm, "chamar_ollama",
                          return_value=DecisaoLLM(oferta_id="nenhum", justificativa="noticia")):
            result = selecionar_oferta("Noticia", "x", "n")
        self.assertEqual(result["tipo"], "nenhum")


if __name__ == "__main__":
    unittest.main()

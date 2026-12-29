import json, tempfile, unittest
from pathlib import Path
from agents import aeo

CORPO=("Idempotência é a propriedade que garante o mesmo efeito ao repetir uma operação em uma API, mesmo com novas tentativas do cliente.\n\n## Como funciona\n\n"
       +"A API guarda a chave da operação idempotência efeito. "*40
       +"\n\n## Fontes\n\n- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110)\n")
def pagina(corpo=CORPO,**meta):
    base={"title":"Idempotência","slug":"idem","date":"2026-01-01","author":"DigitalTech",
          "description":"Idempotência é a propriedade que garante o mesmo efeito ao repetir uma operação em uma API."}
    base.update(meta)
    return aeo.Pagina("artigos","idem","idem.md",{k:v for k,v in base.items() if v},corpo)

class TestAEO(unittest.TestCase):
    def test_pagina_completa_tira_100(self):
        r=aeo.auditar(pagina()); self.assertEqual((r.nota,r.problemas),(100,[]))
    def test_sem_autor_e_sem_fonte(self):
        r=aeo.auditar(pagina(corpo=CORPO.split("## Fontes")[0]+"## Fim\n\nok",author=""))
        self.assertEqual(set(r.criterios_reprovados),{"autoria","fontes"}); self.assertEqual(r.nota,70)
    def test_comentario_em_bloco_de_codigo_nao_vira_titulo(self):
        r=aeo.auditar(pagina(corpo=CORPO+"\n\n```bash\n# um\n# dois\n```\n"))
        self.assertNotIn("hierarquia",r.criterios_reprovados)
    def test_arquivo_sem_front_matter(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"noticia.md"; f.write_text("# Título da notícia\n\nTexto.",encoding="utf-8")
            p=aeo.ler_pagina(f,"noticias")
        self.assertEqual(p.titulo,"Título da notícia"); self.assertIn("markdown",aeo.auditar(p).criterios_reprovados)
    def test_llms_txt_aponta_para_markdown(self):
        self.assertIn("/md/artigos/idem",aeo.gerar_llms_txt([pagina()]))
    def test_sugestao_com_numero_inventado_e_descartada(self):
        resposta={"pergunta_principal":"O que é?","resposta_direta":"Reduz 87% dos erros.","resumo":"Resumo."}
        self.assertIsNone(aeo.sugerir(pagina(),lambda _:json.dumps(resposta)))
        resposta["resposta_direta"]="Garante o mesmo efeito ao repetir a operação."
        self.assertIsNotNone(aeo.sugerir(pagina(),lambda _:json.dumps(resposta)))
if __name__=="__main__": unittest.main()

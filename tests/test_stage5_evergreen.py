from unittest.mock import MagicMock
from types import SimpleNamespace

from agents.pesquisador import avaliar_corroboração_evergreen
from agents.seo import avaliar_gate_seo_geo
from agents.editor import _montar_prompt_artigo
from editorial.evergreen_strategy import selecionar_categoria_evergreen, construir_estrategia_evergreen
from editorial.internal_links import inserir_links_internos
from editorial.quality_gate import avaliar_qualidade_editorial
from repositories.artigo_repository import ArtigoRepository

def _evidencia(url, autor='', grupo=''):
    return {'url': url, 'url_canonica_fonte': url, 'fonte_extraida': True, 'conteudo_fonte': 'Conteúdo integral extraído.', 'autor_fonte': autor, 'site_fonte': grupo}

def test_corrobora_fonte_primaria_e_duas_secundarias_independentes():
    evidencias = [_evidencia('https://nist.gov/guide'), _evidencia('https://reuters.com/a', 'Autor A', 'Reuters'), _evidencia('https://arstechnica.com/b', 'Autor B', 'Ars Technica')]
    resultado = avaliar_corroboração_evergreen(evidencias)
    assert resultado['aprovada'] is True
    assert resultado['fontes_primarias'] == 1
    assert resultado['fontes_secundarias_independentes'] == 2

def test_reprova_duas_fontes_secundarias_do_mesmo_autor():
    evidencias = [_evidencia('https://nist.gov/guide'), _evidencia('https://reuters.com/a', 'Mesmo autor', 'Reuters'), _evidencia('https://arstechnica.com/b', 'Mesmo autor', 'Ars Technica')]
    resultado = avaliar_corroboração_evergreen(evidencias)
    assert resultado['aprovada'] is False
    assert 'menos_de_duas_fontes_secundarias_independentes' in resultado['problemas']

def test_gate_tecnico_exige_cobertura_editorial_ampla():
    corpo = '''## Fundamentos e funcionamento

O conceito explica o mecanismo e a arquitetura do processo, incluindo os componentes que participam da operação e os limites conhecidos da solução. O funcionamento depende da relação entre entradas, validações e resultados observáveis, o que permite entender por que cada etapa existe e como identificar uma falha sem presumir comportamento não documentado.

## Implementação e validação

Na prática, implemente a solução em ambiente isolado e configure entradas controladas. Um exemplo concreto é executar um teste com dados válidos, outro com dados inválidos e um caso extremo. Registre o resultado de cada execução para comparar o comportamento esperado com o comportamento observado e reproduzir a análise posteriormente.

## Aplicação e comparação

A aplicação deve considerar o cenário de uso, os requisitos técnicos e as alternativas disponíveis. Compare vantagens e desvantagens antes de adotar a abordagem, incluindo esforço de manutenção, dependências e compatibilidade. Quando usar uma alternativa mais simples, documente o motivo e os critérios que levaram à decisão.

## Riscos e limitações

As limitações incluem riscos de segurança, falhas de configuração e restrições operacionais. Avalie os cuidados necessários, teste a recuperação e não trate uma demonstração isolada como garantia de funcionamento em produção. A decisão deve considerar evidências, contexto e capacidade de monitoramento.

## Verificação operacional

Execute os passos de validação em uma rotina reproduzível. Verifique logs, permissões, resultados e condições de falha. Um caso de uso real deve mostrar o que foi medido, quais condições foram controladas e quais limitações continuam abertas.

Além disso, documente as premissas e as dependências externas antes de executar a implementação. A validação deve registrar versões, parâmetros relevantes, entradas utilizadas e resultados obtidos, sem expor credenciais ou dados sensíveis. Esses registros permitem repetir o procedimento, comparar versões e identificar regressões quando o ambiente mudar.

Uma revisão técnica também deve explicar como a solução se comporta sob carga, quais componentes podem falhar e quais sinais permitem detectar degradação. Quando não houver medição real, declare essa ausência e não substitua evidência por estimativas inventadas. O leitor precisa distinguir claramente requisitos, hipóteses e resultados observados.

Por fim, indique critérios objetivos para decidir se a abordagem atende ao cenário proposto. Inclua condições de aceitação, limites conhecidos, opções de reversão e pontos que exigem acompanhamento. Uma orientação permanente deve continuar útil depois da publicação e não depender de uma notícia passageira.
'''
    evidencia = {'url': 'https://nist.gov/guide', 'fonte_extraida': True, 'conteudo_fonte': 'Documentação técnica integral.'}
    resultado = avaliar_qualidade_editorial('artigo', 'Guia técnico de implementação e validação', 'Guia prático para entender mecanismos, aplicar testes e avaliar riscos.', corpo, [evidencia])
    assert resultado['aprovada'] is True, resultado['problemas']
    assert len(resultado['cobertura_tecnica']) >= 3

def test_gate_seo_geo_reprova_metadados_incompletos():
    resultado = avaliar_gate_seo_geo({'seo_score': 92, 'geo_score': 84, 'titulo_seo': 'Guia técnico de APIs REST', 'meta_description': 'Descrição curta', 'tags': ['API'], 'imagem_alt': 'Imagem relacionada', 'og_titulo': 'Guia de APIs REST', 'og_description': 'Descrição do guia de APIs REST.', 'keyword_principal': 'API REST', 'perguntas_respondidas': ['O que é API REST?'], 'entidades': ['HTTP']})
    assert resultado['aprovado'] is False
    assert 'meta_description_ausente_ou_fora_do_limite' in resultado['bloqueios']
    assert 'quantidade_de_tags_fora_do_limite' in resultado['bloqueios']
    assert 'alt_de_imagem_insuficiente_ou_generico' in resultado['bloqueios']

def test_gate_seo_geo_aprova_metadados_completos():
    resultado = avaliar_gate_seo_geo({'seo_score': 88, 'geo_score': 75, 'titulo': 'APIs REST', 'titulo_seo': 'Como projetar APIs REST seguras e previsíveis', 'meta_description': 'Aprenda a projetar APIs REST com validação, autenticação, tratamento de erros, controle de acesso e critérios práticos de segurança para aplicações reais.', 'tags': ['API REST', 'HTTP', 'Autenticação'], 'imagem_alt': 'Diagrama de arquitetura de uma API REST com autenticação', 'og_titulo': 'Projeto de APIs REST seguras', 'og_description': 'Critérios técnicos para construir e validar APIs REST em aplicações reais.', 'keyword_principal': 'API REST', 'perguntas_respondidas': ['O que é uma API REST?'], 'entidades': ['HTTP', 'REST']})
    assert resultado['aprovado'] is True, resultado['bloqueios']

def test_links_internos_apenas_para_mencoes_exatas_e_ignora_slug_atual():
    corpo = 'Uma API REST bem projetada separa responsabilidades e valida entradas.\n\nO texto também explica autenticação.'
    catalogo = [{'slug': 'api-rest-segura', 'titulo': 'API REST'}, {'slug': 'outro-artigo', 'titulo': 'Outro artigo'}]
    resultado = inserir_links_internos(corpo, catalogo, slug_atual='outro-artigo')
    assert resultado['quantidade'] == 1
    assert '[API REST](/artigos/api-rest-segura)' in resultado['conteudo_markdown']

def test_categoria_menos_coberta_e_priorizada():
    categorias = ['Inteligência Artificial', 'Programação', 'Banco de Dados']
    catalogo = [{'categoria': 'Programação', 'titulo': 'Testes em Python'}, {'categoria': 'Programação', 'titulo': 'APIs REST'}, {'categoria': 'Banco de Dados', 'titulo': 'Índices SQL'}]
    assert selecionar_categoria_evergreen(categorias, catalogo) == 'Inteligência Artificial'
    estrategia = construir_estrategia_evergreen('Banco de Dados', catalogo, [])
    assert estrategia['cluster_prioritario']
    assert estrategia['demanda_base'].startswith('sinais_editoriais_com_evidencia')

def test_catalogo_de_links_consulta_somente_artigos_publicados():
    db = MagicMock()
    db.execute.return_value.fetchall.return_value = [SimpleNamespace(slug='api-rest-segura', titulo='API REST segura', resumo='Guia técnico', categoria='Desenvolvimento Web')]
    resultado = ArtigoRepository(db).listar_catalogo_publicado_para_links(limite=150)
    sql = str(db.execute.call_args.args[0])
    assert resultado == [{'slug': 'api-rest-segura', 'titulo': 'API REST segura', 'resumo': 'Guia técnico', 'categoria': 'Desenvolvimento Web'}]
    assert "a.status = 'publicado'" in sql
    assert 'ORDER BY a.id DESC' in sql
    assert db.execute.call_args.args[1]['limite'] == 150

def test_prompt_evergreen_exige_profundidade_tecnica():
    prompt = _montar_prompt_artigo('API REST', 'Desenvolvimento Web', {'evidencias': [{'fonte_extraida': True, 'conteudo_fonte': 'Evidência técnica extraída.', 'url': 'https://nist.gov/guide'}]}, {'https://nist.gov/guide'})
    assert 'ESTRUTURA TÉCNICA MÍNIMA' in prompt
    assert 'pré-requisitos' in prompt
    assert 'conclusão técnica' in prompt

def test_links_internos_preservam_links_markdown_existentes():
    corpo = 'Consulte [API REST](https://docs.example.com/api-rest) antes de alterar o contrato.'
    catalogo = [{'slug': 'api-rest-segura', 'titulo': 'API REST'}]
    resultado = inserir_links_internos(corpo, catalogo)
    assert resultado['quantidade'] == 0
    assert resultado['conteudo_markdown'] == corpo

def test_links_internos_nao_alteram_codigo_inline():
    corpo = 'Use `API REST` como identificador e explique API REST no texto corrido.'
    catalogo = [{'slug': 'api-rest-segura', 'titulo': 'API REST'}]
    resultado = inserir_links_internos(corpo, catalogo)
    assert resultado['quantidade'] == 1
    assert '`API REST`' in resultado['conteudo_markdown']
    assert 'explique [API REST](/artigos/api-rest-segura)' in resultado['conteudo_markdown']

def test_reprova_fontes_secundarias_no_mesmo_dominio_registravel():
    evidencias = [_evidencia('https://nist.gov/guide'), _evidencia('https://reuters.com/a', 'Autor A'), _evidencia('https://www.reuters.com/b', 'Autor B')]
    resultado = avaliar_corroboração_evergreen(evidencias)
    assert resultado['aprovada'] is False
    assert resultado['fontes_secundarias_independentes'] == 1

def test_gate_seo_geo_reprova_score_um_ponto_abaixo_do_minimo():
    artigo = {'seo_score': 74, 'geo_score': 60, 'titulo': 'APIs REST', 'titulo_seo': 'Como projetar APIs REST seguras e previsíveis', 'meta_description': 'Aprenda a projetar APIs REST com validação, autenticação, tratamento de erros, controle de acesso e critérios práticos de segurança para aplicações reais.', 'tags': ['API REST', 'HTTP', 'Autenticação'], 'imagem_alt': 'Diagrama de arquitetura de uma API REST com autenticação', 'og_titulo': 'Projeto de APIs REST seguras', 'og_description': 'Critérios técnicos para construir e validar APIs REST em aplicações reais.', 'keyword_principal': 'API REST', 'perguntas_respondidas': ['O que é uma API REST?'], 'entidades': ['HTTP', 'REST']}
    resultado = avaliar_gate_seo_geo(artigo)
    assert resultado['aprovado'] is False
    assert 'seo_score_abaixo_do_minimo:74<75' in resultado['bloqueios']


def test_corroboração_nao_conta_marcas_do_mesmo_grupo_editorial():
    evidencias = [
        _evidencia('https://nist.gov/guide'),
        _evidencia('https://wired.com/story', 'Autor A', 'Wired'),
        _evidencia('https://arstechnica.com/article', 'Autor B', 'Ars Technica'),
    ]
    resultado = avaliar_corroboração_evergreen(evidencias)
    assert resultado['aprovada'] is False
    assert resultado['fontes_secundarias_independentes'] == 1


def test_corroboração_normaliza_espacos_no_nome_do_autor():
    evidencias = [
        _evidencia('https://nist.gov/guide'),
        _evidencia('https://reuters.com/a', 'Jane Doe', 'Reuters'),
        _evidencia('https://apnews.com/b', 'Jane   Doe', 'Associated Press'),
    ]
    resultado = avaliar_corroboração_evergreen(evidencias)
    assert resultado['aprovada'] is False
    assert resultado['fontes_secundarias_independentes'] == 1


def test_links_internos_nao_perdem_prosa_apos_bloco_de_codigo_fechado():
    corpo = (
        "Exemplo de implementação.\\n\\n"
        "```python\\n"
        "endpoint = 'API REST'\\n"
        "```\\n\\n"
        "A explicação também compara API REST com outras arquiteturas."
    )
    catalogo = [{'slug': 'api-rest-segura', 'titulo': 'API REST'}]
    resultado = inserir_links_internos(corpo, catalogo)
    assert resultado['quantidade'] == 1
    assert "endpoint = 'API REST'" in resultado['conteudo_markdown']
    assert "compara [API REST](/artigos/api-rest-segura)" in resultado['conteudo_markdown']

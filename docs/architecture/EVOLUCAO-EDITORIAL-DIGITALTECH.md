# Evolução Editorial DigitalTech

> **Status:** especificação técnica para revisão  
> **Escopo desta entrega:** documentação. Não implementa código, migrations, workflows, publicações ou alterações de infraestrutura.

## 1. Objetivo

Evoluir o Agente DigitalTech para um sistema editorial automatizado que produza e publique conteúdo completo, original, verificável e útil ao leitor. A confiabilidade da publicação e a qualidade editorial são requisitos centrais; SEO e AEO são dimensões complementares, não substitutos da qualidade.

A ordem de prioridade é:

1. Confiabilidade da publicação e recuperação segura.
2. Busca, seleção e validação de imagens.
3. Apuração e qualidade editorial.
4. SEO, AEO e medição de resultados externos.

Não iniciar a criação de novos agentes autônomos como primeira resposta aos problemas atuais. A evolução deve aproveitar os módulos existentes, separar responsabilidades e introduzir componentes independentes somente quando houver necessidade comprovada.

## 2. Princípios e limites

- **Fail closed para publicação:** conteúdo sem imagem aprovada, fontes suficientes ou validação editorial obrigatória não pode ser publicado.
- **Falhas classificadas:** infraestrutura, pesquisa, geração, revisão, imagem, persistência, publicação, SEO/AEO e distribuição devem possuir categorias distintas.
- **Recuperação idempotente:** uma nova tentativa deve retomar o trabalho persistido, não gerar ou publicar duplicatas.
- **Cotas preservadas:** nenhuma recuperação pode contornar limites diários, reservas ou journal.
- **Evidência rastreável:** decisões importantes devem possuir identificadores, estado, motivo e evidência verificável.
- **Sem fallback silencioso:** indisponibilidade não pode ser convertida em sucesso fictício, dado padrão ou imagem genérica.
- **Serviços gratuitos e licenciados como preferência:** qualquer dependência nova deve registrar custo, limites, licença, execução local/remota e alternativa de contingência.
- **Separação de canais:** falha de rede social, análise AEO ou integração comercial não deve cancelar uma publicação editorial válida no portal.
- **Sem escrita não autorizada:** migrations, alterações no Neon, execução manual de workflows, publicações e deploys exigem autorização operacional específica.

## 3. Diagnóstico da linha de base consultada

Esta seção registra fatos observados na branch `main` consultada durante a elaboração. Não substitui nova inspeção antes de cada implementação; o código mais recente continuará sendo a fonte da verdade.

### 3.1 Publicação, banco e recuperação

- `services/database_errors.py` classifica explicitamente `neon_quota_exceeded`, `database_connection_limit` e `database_connectivity`. A classificação não executa retries.
- `services/automatic_publication.py` mantém o journal `automatic_publication_runs`, vínculo entre execução e conteúdo, lease de recuperação, limite de tentativas e eventos nos logs do GitHub Actions.
- O fluxo de recuperação reserva novamente a cota diária e marca a reserva como `uncertain` quando o resultado de uma tentativa não pode ser determinado com segurança.
- `docs/automacao-producao.md` documenta que o Neon pode impedir a gravação do próprio journal; nesse caso, os logs da execução do GitHub Actions são a evidência primária disponível.
- A migration `011_publication_github_trace.sql` está versionada, mas a documentação consultada declara que não foi aplicada ao Neon. Esta especificação não autoriza sua aplicação.
- A documentação operacional consultada informa que as execuções de recuperação de Notícias e Artigos não representam cotas adicionais; os limites transacionais permanecem no banco.

**Consequência:** o HTTP 402 do Neon é uma falha de infraestrutura/preflight, não uma falha editorial ou de imagem. Se a conexão/preflight falhar antes da geração, não se pode concluir que a busca de imagem foi executada ou que falhou. Cada etapa precisa registrar seu próprio estado.

### 3.2 Imagens

A linha de base consultada contém serviços distintos, entre eles:

- `services/imagem_service.py`: busca de capas, com integração Openverse, Wikimedia Commons, Pexels e Pixabay descrita no módulo.
- `radar/images.py`: busca compartilhada por item visual, com Openverse, Wikimedia Commons e Pexels, além de normalização de termos e correspondência textual/canônica.
- `services/capa_original_service.py`: valida bytes reais com Pillow, formato, dimensões e integridade, e persiste a capa aprovada no repositório de imagens do site.
- `services/image_audit.py`: registra eventos na tabela `imagem_auditoria`, mas trata a gravação como best effort; se o banco falha, o evento é enviado ao log e o fluxo continua.

Limitações observadas que precisam ser tratadas na implementação:

1. A correspondência em `radar/images.py` é baseada em tokens, canonicalização, regras e contexto textual. Isso reduz a dependência de palavras literais, mas não comprova compreensão visual do conteúdo dos pixels.
2. Na implementação consultada de `services/imagem_service.py`, a seleção Openverse utiliza escolha aleatória entre resultados retornados em um dos caminhos. A política-alvo deve avaliar candidatos individualmente, não escolher aleatoriamente sem uma decisão comparativa auditável.
3. A validação técnica com Pillow comprova integridade/formato/dimensões, não que a imagem retrate o assunto correto.
4. A auditoria atual não garante trilha persistente por candidato quando o Neon está indisponível.
5. A busca e os metadados variam entre serviços. A implementação deverá normalizar esses resultados em um contrato comum antes da avaliação.
6. Na leitura da branch `main` usada nesta especificação, não foi identificada integração efetiva de CLIP/ONNX ou outro encoder visual no fluxo de decisão. Essa constatação deve ser revalidada antes da implementação.

### 3.3 Gate atual de publicação

O repositório contém verificações que bloqueiam notícias sem URL HTTPS, texto alternativo, origem e vínculo da imagem principal persistida. A política operacional também declara que a publicação exige imagem aprovada, relevante e com licença compatível.

A implementação futura deve garantir que o gate final consuma o resultado completo da validação editorial e visual, e não apenas a presença de URL ou metadados. Uma imagem tecnicamente válida não equivale a uma imagem editorialmente aprovada.

## 4. Arquitetura-alvo

A arquitetura proposta é um pipeline editorial orquestrado, com contratos explícitos e módulos especializados. Os módulos podem continuar no mesmo processo Python; não há requisito de transformá-los em microsserviços ou agentes autônomos separados.

### 4.1 Componentes e responsabilidades

| Componente | Responsabilidade | Não deve fazer |
|---|---|---|
| Orquestrador editorial | Controlar estado, ordem das etapas, cotas, idempotência, tentativas e correlação | Mascarar falhas ou declarar sucesso parcial como publicação |
| Pesquisa e apuração | Coletar fontes, evidências, datas, autoria e contexto; avaliar independência e confiabilidade | Tratar repetição de uma mesma fonte como corroboracão independente |
| Redação | Produzir texto a partir do briefing e das evidências aprovadas | Inventar fatos, citações, números ou fontes |
| Revisor factual/editorial | Verificar afirmações, coerência, originalidade, profundidade, linguagem e adequação ao leitor | Aprovar afirmação factual sem evidência suficiente |
| Serviço de imagens | Consultar fontes licenciadas, normalizar candidatos, verificar metadados, disponibilidade e integridade | Selecionar candidato apenas por ordem ou acaso |
| Avaliador visual | Comparar o conteúdo visual do candidato com o assunto editorial e o contexto | Usar similaridade visual como prova de autenticidade de evento ou pessoa |
| Validador editorial final | Aplicar gates obrigatórios de conteúdo, fontes, imagem, duplicidade e metadados | Permitir publicação por falha de um gate obrigatório |
| Persistência e publisher | Persistir conteúdo e imagem, confirmar vínculo e publicar com idempotência | Publicar conteúdo sem persistência confirmada e imagem aprovada |
| SEO/AEO | Produzir metadados e avaliar estrutura técnica após os gates editoriais | Bloquear publicação por score AEO ou recomendação opcional |
| Distribuição social/comercial | Distribuir conteúdo já publicado e registrar resultados separadamente | Ser dependência síncrona da publicação no portal |
| Observabilidade | Correlacionar eventos, decisões, métricas e falhas por execução | Expor segredos, tokens ou dados pessoais nos logs |

### 4.2 Sequência lógica

1. Reservar cota e registrar a execução/journal.
2. Pesquisar pauta e reunir evidências.
3. Validar suficiência, qualidade e independência das fontes.
4. Redigir conteúdo.
5. Revisar fatos, originalidade, profundidade e clareza.
6. Buscar e avaliar candidatos de imagem.
7. Executar validação técnica, de licença, textual e visual.
8. Executar validação editorial final.
9. Persistir conteúdo, imagem, metadados e vínculo de publicação.
10. Publicar no portal e confirmar o resultado.
11. Executar SEO/AEO e distribuição em fluxos desacoplados.
12. Registrar métricas e resultados externos.

A sequência exata de operações de banco deverá respeitar as transações e os contratos existentes. O princípio obrigatório é não marcar como publicado antes da confirmação do commit/publicação correspondente.

## 5. Contratos entre módulos

Os contratos abaixo são **interfaces lógicas propostas**, não schemas SQL existentes nem autorização para criar migrations. A implementação deverá adaptá-los aos modelos e repositórios reais depois de inspecionar a branch de trabalho.

### 5.1 Contexto da execução editorial

Campos mínimos:

- `execution_id`: identificador único da execução.
- `content_type`: artigo, notícia, investigação ou Radar, conforme fluxo suportado.
- `slug`: identificador editorial estável.
- `stage`: etapa atual.
- `status`: pending, running, succeeded, failed, deferred ou uncertain.
- `attempt`: número da tentativa.
- `quota_reservation_id`: referência à reserva, quando aplicável.
- `journal_run_id`: referência ao journal, quando disponível.
- `github_run_id`, `github_run_attempt`, `github_sha`, `github_ref`: correlação operacional, quando disponível.
- `started_at`, `finished_at`: timestamps.
- `error_category` e `error_detail`: falha sanitizada, quando houver.

O contexto deve ser propagado entre os módulos sem depender de variáveis globais mutáveis.

### 5.2 Candidato de imagem

Cada candidato deve ser normalizado antes da avaliação:

| Campo | Significado |
|---|---|
| `candidate_id` | Identificador estável dentro da execução |
| `provider` | Banco/provedor de origem |
| `provider_asset_id` | ID do ativo na origem, quando disponível |
| `query_original` | Consulta original em português |
| `query_variants` | Consultas alternativas e idiomas usados |
| `image_url` | URL candidata |
| `landing_page_url` | Página de origem/licenciamento |
| `title`, `alt_text`, `description` | Metadados originais, sem tradução destrutiva |
| `creator` | Autor/criador informado pela fonte |
| `license_id`, `license_url` | Licença e referência verificável |
| `width`, `height`, `mime_type`, `file_hash` | Evidências técnicas |
| `availability_status` | reachable, unavailable, timeout, blocked ou unknown |
| `semantic_evidence` | Conceitos correspondentes e ausentes |
| `visual_evidence` | Modelo/versão, score e resultado visual |
| `context_evidence` | Compatibilidade com o contexto da pauta |
| `technical_status` | Resultado de formato, dimensões e integridade |
| `license_status` | Resultado da política de licença e atribuição |
| `decision` | approved ou rejected |
| `rejection_reasons` | Lista de códigos e explicações |
| `evaluated_at` | Timestamp da avaliação |

Não sobrescrever os metadados originais com texto traduzido. Traduções, sinônimos e canonicalização devem ser evidências auxiliares, preservando o material recebido do provedor.

### 5.3 Resultado da validação de imagem

O serviço deve retornar um objeto de decisão com:

- `status`: approved ou rejected;
- `candidate_id`;
- `checks`: resultados individuais de semântica, visão, contexto, disponibilidade, integridade, dimensões, formato, licença e atribuição;
- `scores`: valores numéricos apenas quando produzidos por avaliadores identificados;
- `threshold_profile`: versão da política/limiares usados;
- `model_name` e `model_version`, quando houver avaliação visual;
- `reason_codes`: códigos determinísticos;
- `evidence_refs`: referências para os metadados e artefatos de evidência;
- `decision_timestamp`.

A ausência de score não pode ser convertida em score zero nem em aprovação. Falha do avaliador visual deve resultar em candidato não aprovado até que outro caminho confiável conclua a avaliação.

### 5.4 Resultado editorial

O validador final deve produzir:

- `editorial_status`: approved ou rejected;
- `source_check`: suficiência, credibilidade e independência;
- `factual_check`: afirmações verificadas, pendentes e rejeitadas;
- `originality_check`: sobreposição/repetição e contribuição própria;
- `depth_check`: contexto, explicação e utilidade;
- `language_check`: português brasileiro, clareza e consistência;
- `image_decision_id`: referência à decisão de imagem aprovada;
- `metadata_check`: autoria, slug, categoria, descrição e campos obrigatórios;
- `blocking_reasons`: motivos objetivos que impedem publicação.

O score agregado, se existir, é diagnóstico. Não pode compensar falha em um requisito obrigatório.

## 6. Estratégia de busca e validação de imagens

### 6.1 Preservar fontes e licenças

A implementação deve preservar os provedores licenciados já utilizados, após confirmar a configuração efetiva de cada fluxo. A expansão de provedores exige análise de licença, termos de uso, estabilidade, atribuição e limites de requisição.

Não assumir que estar indexada no Openverse ou Wikimedia significa que toda imagem é livre para qualquer uso. A licença deve ser verificada no registro do ativo e na página de origem.

Política mínima:

- Rejeitar licença ausente, não identificada, incompatível ou com restrição não permitida pela política editorial.
- Rejeitar URL de origem/licença que não permita verificar os termos aplicáveis.
- Para licenças com exigência de atribuição, exigir autor/criador e crédito/link conforme a licença.
- Para CC0/PDM, a ausência de nome de autor não invalida automaticamente o domínio público, mas origem e declaração de licença devem permanecer comprováveis; registrar autor como desconhecido sem inventar identidade.
- Não inferir licença pela extensão do arquivo, domínio, thumbnail ou texto do resultado de busca.
- Preservar os metadados originais e a URL da página de atribuição.

A lista de licenças permitidas deve ser uma política versionada, revisada quanto ao uso editorial/comercial e compatível com a atribuição exigida. Mudanças nessa lista requerem revisão explícita.

### 6.2 Avaliar vários candidatos

A busca deve:

1. Construir consulta em português a partir do assunto central, entidade, produto, tecnologia ou evento.
2. Gerar variantes em inglês e sinônimos técnicos quando úteis, sem perder o assunto principal.
3. Consultar os provedores licenciados configurados.
4. Normalizar e deduplicar candidatos por URL, ID do ativo e hash, quando disponível.
5. Avaliar todos os candidatos até atingir um limite de busca configurável ou esgotar os resultados.
6. Rejeitar cada candidato com motivo específico e continuar para o próximo.
7. Selecionar o melhor candidato aprovado pela política; não escolher aleatoriamente entre resultados não avaliados.
8. Se todos forem rejeitados ou indisponíveis, retornar falha explícita de imagem e bloquear publicação.

O limite de candidatos e de requisições deve ser configurável para respeitar rate limits e tempo máximo do workflow. O limite não pode reduzir os gates de qualidade.

### 6.3 Evidência textual e multilíngue

A análise textual deve considerar título, alt, descrição, tags, entidade, contexto editorial e variantes PT/EN.

Regras:

- Não exigir correspondência literal de todas as palavras do título.
- Comparar conceitos centrais e relações semânticas, incluindo sinônimos e nomes técnicos equivalentes.
- Tratar números de versão e nomes próprios como sinais de precisão: ausência do número não reprova automaticamente; um número conflitante explícito pode reprovar.
- Não permitir que termos genéricos como tecnologia, computador ou internet sejam suficientes isoladamente.
- Usar o corpo/briefing como contexto, sem deixar que termos secundários substituam o assunto central.
- Registrar conceitos esperados, encontrados e ausentes.

### 6.4 Comparação visual real

A comparação visual deve analisar os pixels/representação visual do candidato, além dos metadados textuais. A solução pode avaliar encoder multimodal/visão executado localmente ou serviço externo, mas a escolha depende de benchmark, custo, licença, disponibilidade, requisitos de privacidade e compatibilidade do runner.

O avaliador deve responder, no mínimo:

- O que a imagem aparenta representar?
- Quais objetos, entidades ou cenas relevantes estão presentes?
- A imagem é compatível com o assunto central e com o contexto editorial?
- A imagem é genérica demais para comprovar a relação temática?
- Há contradição visual clara com a pauta?

A similaridade de embeddings ou uma descrição gerada por modelo não prova que uma fotografia seja autêntica, recente, de determinada pessoa ou de um evento específico. Para notícias sobre eventos, pessoas, empresas ou produtos, a origem e o contexto da imagem devem ser confirmados separadamente por fonte confiável.

O resultado visual deve guardar modelo, versão, configuração, score, descrição/atributos observados e decisão. Não fixar limiares arbitrários antes da avaliação empírica.

### 6.5 Validação técnica e URL indisponível

Para cada candidato:

- Validar URL HTTPS e destino público, incluindo redirecionamentos e controles anti-SSRF.
- Fazer requisição GET compatível com provedores que bloqueiam HEAD.
- Aplicar timeout, limite de bytes e número máximo de redirecionamentos.
- Verificar status HTTP, assinatura real, decodificação, formato, dimensões e integridade dos bytes.
- Calcular hash dos bytes para deduplicação e futura reconciliação.
- Não confiar exclusivamente no Content-Type declarado pelo servidor.
- Se URL estiver indisponível, expirada, bloqueada ou entregar conteúdo inválido, registrar o motivo e avaliar o próximo candidato.
- Se todos os candidatos falharem, não publicar; registrar `image_candidates_exhausted` ou categoria equivalente.

### 6.6 Decisão final do candidato

Um candidato só pode ser aprovado quando todos os gates obrigatórios forem positivos:

1. Relação semântica suficiente com o assunto.
2. Compatibilidade visual confirmada.
3. Contexto editorial compatível.
4. URL acessível e segura.
5. Arquivo íntegro e formato/dimensões aceitos.
6. Licença válida e verificável.
7. Atribuição completa quando exigida.
8. Metadados e origem preservados.

Nenhuma média ou score alto pode compensar falha em licença, integridade, segurança, relevância visual ou atribuição obrigatória.

## 7. Base de avaliação e benchmark visual

A correção de imagens não será considerada concluída apenas porque uma função retorna uma imagem ou porque testes unitários passam com mocks.

### 7.1 Composição do conjunto de avaliação

Criar um dataset versionado, com origem/licença dos exemplos e rótulos revisados. Deve conter:

- Pares corretos em português e inglês.
- Sinônimos e variações terminológicas.
- Títulos longos e curtos.
- Nomes de produtos, empresas, tecnologias e versões.
- Imagens genéricas de tecnologia.
- Imagens de assunto próximo, porém incorreto.
- Imagens com objetos visualmente conflitantes.
- Metadados em inglês para pauta em português e vice-versa.
- URLs válidas, indisponíveis, expiradas, redirecionadas e com erro.
- Licenças aceitas, não aceitas, ausentes e ambíguas.
- Casos de atribuição obrigatória com autoria presente e ausente.
- Arquivos truncados, MIME incorreto, formatos não suportados e dimensões insuficientes.

Os rótulos devem ser definidos por revisão humana baseada no assunto e na evidência disponível, não pelo próprio modelo avaliado. Separar conjuntos de desenvolvimento, validação e teste; evitar que a mesma imagem ou variações quase idênticas vazem entre eles.

### 7.2 Matriz obrigatória de cenários

| Cenário | Resultado esperado |
|---|---|
| Imagem correta com metadados em português | Aprovar se todos os gates forem atendidos |
| Imagem correta com metadados em inglês | Aprovar se todos os gates forem atendidos |
| Imagem correta com sinônimo, sem palavra literal do título | Aprovar quando a equivalência semântica e visual for demonstrada |
| Imagem genérica de tecnologia | Rejeitar quando não comprovar o assunto central |
| Imagem de assunto diferente | Rejeitar |
| Imagem visualmente incompatível, mas com palavras-chave no alt/title | Rejeitar |
| URL indisponível e segundo candidato válido | Rejeitar o primeiro e aprovar o segundo se passar todos os gates |
| Todos os candidatos indisponíveis | Bloquear publicação |
| Licença ausente, incompatível ou não verificável | Rejeitar |
| Licença com atribuição obrigatória e autor/crédito ausente | Rejeitar |
| Arquivo íntegro, mas visualmente incorreto | Rejeitar |
| Arquivo corrompido ou dimensões insuficientes | Rejeitar |
| Versão explicitamente conflitante | Rejeitar |
| Imagem correta sem número de versão nos metadados | Não rejeitar apenas pela ausência do número |

### 7.3 Métricas

Medir no mínimo:

- **Precisão de aprovação:** aprovadas corretas / total aprovado.
- **Recall de imagens corretas:** imagens corretas aprovadas / total de imagens corretas.
- **Taxa de falso positivo:** incorretas aprovadas / total de incorretas.
- **Taxa de falso negativo:** corretas rejeitadas / total de corretas.
- **Taxa de recuperação:** casos com candidato substituto válido / casos com falha do primeiro candidato.
- **Taxa de rejeição por licença/autoria.**
- **Taxa de falha técnica por provedor.**
- **Tempo médio e número de candidatos avaliados por pauta.**

Reportar métricas gerais e por idioma, provedor, categoria editorial e tipo de imagem. Não ocultar falsos negativos para aumentar a precisão, nem falsos positivos para aumentar o recall.

### 7.4 Critério de aprovação do benchmark

Os limiares numéricos de precisão, recall e falso positivo devem ser definidos após construir o conjunto rotulado e medir a linha de base. Não atribuir números arbitrários antes disso.

A aprovação exige:

- todos os cenários obrigatórios da matriz cobertos por testes automatizados;
- benchmark separado dos testes unitários com mocks;
- relatório com matriz de confusão e métricas por segmento;
- revisão manual de amostra de aprovações e rejeições;
- evidência de que imagens genéricas e visualmente incorretas não passam;
- evidência de que imagens corretas PT/EN não são descartadas por ausência de palavras literais;
- decisão e limiares versionados e reproduzíveis.

## 8. Auditoria e observabilidade

### 8.1 Trilha por candidato

Registrar, para cada candidato, consulta, provedor, URL/ID, metadados originais, licença, autoria, disponibilidade, hash, verificações técnicas, evidências semânticas, resultado visual, modelo/versão, decisão e motivos de rejeição.

Não armazenar conteúdo desnecessário de páginas de terceiros nem credenciais. Sanitizar URLs e mensagens de erro para remover tokens e parâmetros secretos.

### 8.2 Persistência da auditoria quando o Neon falhar

O estado atual de `services/image_audit.py` trata a gravação no banco como best effort. Isso não basta para garantir evidência auditável durante indisponibilidade do Neon.

A solução deve produzir evidência independente da disponibilidade do banco, associada ao `execution_id`, por exemplo em logs estruturados e artefato JSON do workflow com retenção definida. Quando o banco estiver disponível, os eventos podem ser sincronizados para a tabela de auditoria. A estratégia final deve considerar retenção, privacidade, limites de artefatos e risco de exposição pública.

Se a evidência mínima de decisão não puder ser produzida, o candidato não pode ser aprovado. Falha de persistência no Neon não deve ser confundida com falha visual; deve ser registrada como falha de infraestrutura/auditoria.

### 8.3 Códigos de motivo

Adotar códigos estáveis, por exemplo:

- `semantic_mismatch`
- `visual_mismatch`
- `generic_image`
- `context_mismatch`
- `url_unavailable`
- `unsafe_redirect`
- `invalid_image_bytes`
- `unsupported_format`
- `insufficient_dimensions`
- `license_missing`
- `license_incompatible`
- `license_unverifiable`
- `attribution_missing`
- `candidate_approved`
- `image_candidates_exhausted`
- `visual_evaluator_unavailable`

Os códigos são categorias propostas; sua nomenclatura definitiva deve ser centralizada para evitar divergência entre módulos.

## 9. Tratamento de falhas e recuperação

### 9.1 Matriz de falhas

| Falha | Classificação | Comportamento obrigatório |
|---|---|---|
| Neon HTTP 402/quota excedida | Infraestrutura: `neon_quota_exceeded` | Não iniciar ou continuar operação que dependa do banco; não classificar como falha editorial/imagem; não repetir imediatamente |
| Limite de conexões | Infraestrutura: `database_connection_limit` | Encerrar etapa dependente do banco e seguir política controlada de recuperação |
| Timeout/conexão recusada | Infraestrutura: `database_connectivity` | Não simular persistência nem publicação |
| Falha de journal antes de reservar execução/cota | Infraestrutura/controle | Não iniciar geração que exija reserva; preservar evidência no log do workflow |
| Falha de provedor de imagem | Dependência de imagem | Registrar provedor e tentar candidatos/provedores alternativos dentro dos limites |
| URL de imagem indisponível | Candidato de imagem | Rejeitar candidato e avaliar o próximo |
| Nenhuma imagem aprovada | Falha editorial de imagem | Bloquear publicação e manter conteúdo em estado recuperável, se já persistido com segurança |
| Avaliador visual indisponível | Dependência de validação | Não aprovar por fallback textual; tentar caminho validado alternativo ou bloquear |
| Fonte insuficiente/não verificável | Falha editorial de apuração | Bloquear publicação ou retornar à pesquisa |
| Erro factual grave | Falha editorial | Bloquear publicação |
| Falha de persistência | Infraestrutura/persistência | Não publicar; manter estado e evidências recuperáveis |
| Resultado de publicação indeterminado | Estado `uncertain` | Reconciliar antes de repetir; não duplicar publicação |
| Falha de SEO/AEO opcional | Pós-publicação | Registrar separadamente; não cancelar publicação editorial válida |
| Falha em rede social/comercial | Distribuição | Registrar e tentar separadamente; não cancelar publicação no portal |

### 9.2 Neon 402

O HTTP 402 não significa que o conteúdo, a imagem ou a revisão editorial estejam errados. É uma restrição de infraestrutura/conta.

Comportamento requerido:

1. Classificar o erro usando a camada de classificação de banco.
2. Interromper operações que exijam persistência ou reserva de cota.
3. Não iniciar geração/publicação se a reserva obrigatória não foi confirmada.
4. Não registrar falha como `image_error`, `editorial_error` ou `schema_error`.
5. Não executar retry imediato de escrita nem aumentar pool para tentar contornar quota.
6. Preservar no log do GitHub Actions o ID da execução, etapa, categoria e mensagem sanitizada.
7. Retomar apenas por rotina controlada, idempotente e após a infraestrutura permitir a operação.
8. Antes de qualquer republicação, reconciliar o journal, o conteúdo persistido, a reserva e o estado do repositório do site.

Não presumir que todo erro de preflight é 402 sem evidência do log da execução específica.

### 9.3 Conteúdo recuperável sem imagem

Avaliar um estado intermediário persistido para conteúdo que já passou pela revisão editorial, mas ainda não possui imagem aprovada. A implementação deverá decidir, com base nos modelos e transações existentes, se isso pode ser representado sem migration ou se exige alteração de schema.

Requisitos:

- Não publicar enquanto não houver imagem aprovada.
- Não consumir nova cota editorial para cada tentativa de imagem, salvo regra explícita já aprovada.
- Não reexecutar redação/pesquisa se o conteúdo aprovado puder ser reutilizado.
- Manter o mesmo identificador/slug e journal, com tentativas rastreadas.
- Retomar a busca de imagem sem duplicar artigo/notícia.
- Se a persistência estiver indisponível, não alegar que o conteúdo foi preservado no Neon; manter apenas evidência temporária segura e encerrar sem publicação.
- A política de retenção de artefatos temporários deve ser definida antes da implementação.

### 9.4 Cotas, idempotência e journal

- A reserva diária é autoridade para permitir a execução; não usar contadores locais como substituto.
- Uma mesma combinação de tipo editorial e slug não pode gerar publicação duplicada.
- Repetição após timeout de publicação deve consultar/reconciliar estado remoto antes de novo commit.
- Estado `uncertain` não pode ser liberado automaticamente sem reconciliação.
- Lease expirado pode permitir recuperação somente conforme as regras existentes e com exclusão concorrente segura.
- A tentativa de recuperação deve registrar evento `started`, `completed`, `failed` ou `deferred` com correlação.
- Nenhuma alteração de schema ou migration é autorizada por esta especificação.

## 10. Validador editorial final

A aprovação editorial deve ser baseada em gates independentes:

1. **Fontes:** quantidade e qualidade suficientes para o tipo de conteúdo; independência real entre fontes; preferência por fontes primárias e oficiais.
2. **Afirmações:** fatos, números, datas, citações e relações causais apoiados por evidência; separar fato, inferência e opinião.
3. **Atualidade:** data de publicação e contexto temporal corretos para notícias.
4. **Originalidade:** contribuição própria, síntese e explicação; evitar paráfrase superficial ou duplicação de conteúdo existente.
5. **Profundidade:** contexto, implicações, limitações e utilidade prática proporcionais à pauta.
6. **Linguagem:** português brasileiro claro, precisão técnica, coerência, ausência de repetição e estrutura legível.
7. **Imagem:** decisão aprovada com evidência rastreável, licença e atribuição válidas.
8. **Integridade:** slug, categoria, autoria, metadados e conteúdo completos; detecção de duplicidade.
9. **SEO obrigatório:** título, descrição, canonical/URL e estrutura semântica quando aplicáveis ao tipo de página.

Falha em qualquer gate obrigatório bloqueia publicação. Recomendações não obrigatórias devem ser registradas como observações, não transformadas em bloqueios arbitrários.

## 11. SEO, AEO e medição externa

SEO/AEO deve apoiar conteúdo editorial de qualidade, nunca substituir apuração, originalidade ou utilidade.

Medir separadamente:

- **Google Search Console:** indexação, impressões, cliques, CTR, posição média, consultas e páginas.
- **Portal:** sessões, páginas por sessão, engajamento e tráfego de referência, conforme ferramentas disponíveis.
- **Referências externas/IA:** citações e links verificáveis, fonte da menção, URL, data e contexto.
- **Qualidade editorial:** correções pós-publicação, atualização, fontes verificadas, profundidade e utilidade.
- **Operação:** sucesso por etapa, duração, taxa de recuperação, falhas por categoria, duplicidades e publicações confirmadas.
- **Imagens:** precisão, recall, falsos positivos/negativos, falhas por provedor, substituição e tempo de avaliação.

Não tratar score interno AEO como métrica de ranking do Google ou prova de citação por sistemas de IA. Não prometer indexação, ranking ou citações com base em uma nota interna.

## 12. Critérios de aceitação da correção de imagens

A correção só será considerada concluída quando todos os critérios abaixo forem demonstrados com evidência reproduzível:

1. Imagens corretas com metadados em português são aprovadas.
2. Imagens corretas com metadados em inglês são aprovadas.
3. Imagens genéricas ou de assunto diferente são rejeitadas.
4. URL indisponível provoca rejeição do candidato e avaliação de alternativas.
5. Licença ausente, inválida, incompatível ou não verificável é rejeitada.
6. Autoria/atribuição ausente é rejeitada quando exigida pela licença.
7. Imagem tecnicamente válida, mas visualmente incorreta, é rejeitada.
8. Imagem correta não é descartada apenas por ausência de palavras literais no título.
9. A decisão de cada candidato possui evidências auditáveis e motivo explícito.
10. Publicação não ocorre sem imagem aprovada e vinculada ao conteúdo.
11. Falha do Neon não é contabilizada como falha de imagem.
12. Testes demonstram substituição por candidato válido e bloqueio quando todos falham.

Evidências mínimas: relatório do benchmark, resultados dos testes automatizados, amostras revisadas manualmente, logs/artefatos de decisões, execução de CI e confirmação do gate final. Testes exclusivamente mockados não comprovam a operação real dos provedores.

## 13. Fases de implementação

### Fase 0 — Especificação e baseline

- Revisar este documento e validar os contratos com o código atual.
- Mapear todos os fluxos de Notícias, Artigos, Investigação e Radar que compartilham busca/publicação.
- Identificar diferenças de schema e transações sem executar migrations.
- Registrar baseline de testes, métricas e falhas conhecidas.
- Definir dataset e política de licença.

**Saída:** especificação revisada, matriz de impacto e benchmark inicial.

### Fase 1 — Confiabilidade da publicação

- Confirmar classificação de falhas de banco em todos os pontos de entrada.
- Garantir que preflight, reserva, journal e publicação tenham estados distintos.
- Verificar preservação de cotas, leases, idempotência e estado uncertain.
- Desacoplar AEO e redes sociais da publicação editorial.
- Definir recuperação de conteúdo revisado sem imagem e reconciliação após falhas.

**Saída:** testes de falha e recuperação, sem duplicidade e sem publicação sem persistência.

### Fase 2 — Reestruturação da validação de imagens

- Normalizar provedores em um contrato único de candidato.
- Implementar avaliação sequencial/multicandidato com fallback.
- Implementar comparação visual real após benchmark do modelo escolhido.
- Combinar evidências textuais, visuais, técnicas, contextuais e de licença.
- Registrar auditoria individual por candidato fora da dependência exclusiva do Neon.
- Integrar o gate final ao publisher.

**Saída:** todos os critérios da seção 12 demonstrados.

### Fase 3 — Qualidade editorial

- Melhorar pesquisa, independência e confiabilidade das fontes.
- Reforçar verificação de afirmações e datas.
- Medir originalidade, profundidade e utilidade.
- Adicionar avaliação pós-publicação e processo de correção/atualização.

**Saída:** critérios editoriais mensuráveis e amostras revisadas.

### Fase 4 — SEO, AEO e medição

- Integrar metadados e estrutura técnica com o portal.
- Acompanhar Search Console e métricas de indexação.
- Monitorar referências externas e citações verificáveis por IA.
- Relacionar métricas externas com qualidade e tipo de conteúdo.

**Saída:** painel/relatório que diferencia qualidade, alcance e operação.

### Fase 5 — Distribuição desacoplada

- Executar redes sociais e integrações comerciais após confirmação da publicação no portal.
- Registrar sucesso/falha por canal.
- Aplicar limites e políticas próprias sem bloquear o fluxo editorial.

**Saída:** distribuição independente e observável.

## 14. Estratégia de testes e evidências

A validação deve combinar:

- testes unitários para normalização, políticas e classificação;
- testes de integração com respostas reais gravadas/fixtures dos provedores, respeitando termos e sem depender de rede em cada CI;
- testes controlados de disponibilidade, redirecionamento, timeout e arquivo corrompido;
- benchmark visual rotulado e versionado;
- testes de integração do gate editorial e publisher;
- testes de recuperação com falha antes/depois de reserva, persistência e publicação;
- testes de idempotência e concorrência;
- CI completo na PR;
- verificação operacional somente com autorização específica, sem disparar publicações reais durante a fase de documentação.

Cada evidência deve identificar commit SHA, versão de política/modelo, conjunto de avaliação e resultado. Não declarar conclusão com base apenas em build verde ou contagem de testes.

## 15. Riscos e decisões ainda abertas

Antes da implementação, decidir e documentar:

1. Modelo visual concreto: execução local ou serviço externo, licença, tamanho, memória, velocidade e custo.
2. Limiar de aprovação visual após benchmark; não definir por intuição.
3. Política editorial de licenças permitidas e atribuição por licença.
4. Limite de candidatos e orçamento de tempo/requisições por execução.
5. Formato e retenção de artefatos de auditoria fora do Neon.
6. Representação de conteúdo recuperável sem imagem no schema atual ou em mudança futura autorizada.
7. Como conciliar os estados do journal, reserva diária, registro editorial e commit no repositório do portal em resultados indeterminados.
8. Quais fluxos compartilham efetivamente o mesmo serviço de imagem e quais mantêm adaptadores próprios.

## 16. Fora do escopo desta entrega

Esta especificação não:

- implementa comparação visual, benchmark, novos agentes ou refatoração;
- cria ou aplica migrations;
- altera dados do Neon;
- modifica workflows ou cron;
- executa geração, recuperação ou publicação;
- altera a branch `main`;
- integra PRs existentes;
- realiza deploy no Render ou Vercel;
- declara que a correção de imagens ou a recuperação editorial já está concluída.

## 17. Definição de pronto da especificação

O documento estará pronto para orientar implementação quando:

- os contratos forem conferidos com os módulos e modelos vigentes;
- cada requisito tiver componente responsável e evidência de aceitação;
- o benchmark e a política de licença estiverem definidos;
- as transições de estado e recuperação estiverem revisadas;
- riscos e decisões abertas tiverem responsáveis/decisões explícitas;
- a implementação for aprovada em etapa separada.

A aprovação deste documento não autoriza automaticamente qualquer escrita no Neon, migration, publicação, workflow manual ou deploy.

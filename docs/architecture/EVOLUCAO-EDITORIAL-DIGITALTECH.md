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

---

## 18. Decisões técnicas da revisão — 29/12/2026

Esta seção fecha decisões de arquitetura que podem ser tomadas com as evidências disponíveis e separa o que ainda depende de benchmark. Ela complementa as seções anteriores; não declara modelo visual aprovado nem correção implementada.

### 18.1 Modelo visual: candidato principal para benchmark

**Decisão:** usar `google/siglip2-base-patch16-224` como primeiro candidato do benchmark técnico, sem habilitá-lo em produção antes dos critérios desta seção.

Justificativa:

- O model card publica a licença Apache 2.0, apropriada como ponto de partida para avaliação em um portal que pode ter finalidade comercial.
- O modelo é apresentado para classificação zero-shot e recuperação imagem-texto.
- A variante Base possui aproximadamente 0,4 bilhão de parâmetros. A referência MTEB consultada estima cerca de 1,4 GB de memória para essa variante; o consumo real do processo deve ser medido no runner e não inferido apenas desse número.
- A família SigLIP 2 é descrita na publicação técnica como uma família de encoders vision-language multilíngues. Isso não garante, por si só, precisão adequada em português brasileiro no domínio editorial DigitalTech.

Referências do modelo e paper:
- https://huggingface.co/google/siglip2-base-patch16-224
- https://arxiv.org/abs/2502.14786
- https://docs.mteb.org/overview/available_models/image_text/

**Alternativas não escolhidas como padrão local gratuito:**

- `jinaai/jina-clip-v2`: tem suporte multilíngue amplo, mas o checkpoint para download/self-host é CC BY-NC 4.0. A própria documentação da Jina diferencia o uso do checkpoint local da oferta comercial via API/marketplaces. Não adotar o checkpoint local para o portal sem revisão jurídica/licencial específica; API comercial exigiria avaliação de custo, credenciais e disponibilidade.
- `visheratin/nllb-clip-base-siglip`: o model card também declara CC BY-NC 4.0. Não adotar como padrão local para uso comercial.

Referências:
- https://jina.ai/models/jina-clip-v2/
- https://huggingface.co/jinaai/jina-clip-v2
- https://huggingface.co/visheratin/nllb-clip-base-siglip

### 18.2 Limitações e modo de uso do SigLIP 2

O SigLIP 2 será usado como **avaliador de compatibilidade imagem-texto**, não como verificador universal de verdade.

A avaliação deverá:

1. Construir descrições positivas curtas e específicas do assunto visual esperado.
2. Construir descrições negativas difíceis, incluindo imagens genéricas de tecnologia e assuntos próximos que não correspondem à pauta.
3. Comparar cada imagem com variantes de consulta em português brasileiro e inglês, mantendo os resultados separados.
4. Preservar os scores brutos por idioma e por prompt; não assumir que o maior score, a média ou uma tradução automática seja a agregação correta antes do benchmark.
5. Registrar a versão exata do checkpoint, processor, biblioteca, precisão numérica e configuração de inferência.
6. Usar a saída como uma evidência entre várias. Licença, autoria, contexto, URL, integridade e revisão editorial continuam sendo gates independentes.

O score de similaridade não é probabilidade calibrada de que a imagem esteja correta. Tampouco comprova autenticidade, data, identidade de pessoa, local ou participação em evento. Para essas afirmações, exigir origem contextual verificável.

### 18.3 Plano de execução e compatibilidade operacional

A primeira avaliação deverá executar o modelo localmente, sem chave de API e sem dependência de serviço pago. O benchmark precisa medir:

- tempo de download inicial e tamanho efetivo dos pesos;
- memória máxima do processo;
- latência de carregamento e inferência por imagem;
- imagens por minuto no runner que executa os workflows;
- estabilidade em CPU, sem presumir disponibilidade de GPU;
- impacto no tempo total e no limite de execução do workflow;
- compatibilidade de dependências com Python e bibliotecas já usadas pelo repositório.

Não adicionar `torch`, `transformers`, `onnxruntime` ou pesos ao ambiente de produção antes desse teste. A exportação ONNX/quantização pode ser investigada como otimização posterior, mas não é pré-requisito nem decisão já tomada. O caminho de inferência escolhido deve ser reproduzível e manter equivalência de resultados dentro de tolerância medida.

**Gate para avançar:** SigLIP 2 Base só poderá ser recomendado para produção se passar no benchmark em português e inglês, reduzir falsos positivos em relação à linha de base textual e couber no orçamento de memória/tempo do runner. Se não passar, comparar outro modelo com licença comercialmente compatível; não flexibilizar os critérios editoriais para acomodar o modelo.

### 18.4 Calibração dos limiares

**Decisão:** não fixar agora qualquer valor numérico de similaridade, margem entre positivo/negativo ou score mínimo. Os scores dependem do checkpoint, processor, prompts, idioma, domínio e conjunto de avaliação.

Procedimento obrigatório:

1. Congelar uma versão do dataset rotulado e separar desenvolvimento, validação e teste.
2. Manter exemplos relacionados, mas incorretos, como hard negatives.
3. Calcular distribuição dos scores para positivos e negativos, separada por idioma e categoria editorial.
4. Gerar curvas precision-recall e ROC e matriz de confusão.
5. Escolher o limiar no conjunto de validação conforme política de risco editorial: priorizar baixa taxa de falso positivo; não otimizar acurácia agregada se isso esconder falsos positivos em categorias críticas.
6. Medir o resultado uma única vez no conjunto de teste reservado, sem reajustar o limiar usando esses exemplos.
7. Registrar o limiar junto com checkpoint, processor, prompts, dataset, data e commit.
8. Recalibrar quando houver mudança de modelo, processor, prompt, provedor ou distribuição editorial relevante.

O limiar deve ser acompanhado de intervalo de confiança e tamanho da amostra. Resultados por idioma/categoria não podem ser substituídos somente por uma média global.

**Critério de decisão:** o responsável editorial deverá aprovar previamente a taxa máxima aceitável de falsos positivos e a precisão mínima desejada, com base no risco. A equipe técnica então escolhe o limiar que satisfaz esses requisitos e preserva o maior recall possível. Se nenhum limiar satisfizer os requisitos, o modelo é reprovado para produção.

Enquanto não houver benchmark suficiente, o sistema permanece em modo de avaliação e não pode usar o score do modelo para liberar publicação automaticamente.

### 18.5 Dataset e rotulagem

O benchmark inicial deve incluir exemplos extraídos de casos reais de erro conhecidos, desde que seu uso e armazenamento sejam permitidos, e novos exemplos licenciados ou criados para teste.

Cada item deve conter:

- identificador do exemplo;
- assunto/briefing editorial;
- idioma original e idioma da descrição usada;
- categoria editorial;
- referência da imagem e hash;
- rótulo humano: correta, genérica, relacionada-mas-incorreta ou incompatível;
- justificativa do rótulo;
- licença/origem do exemplo;
- divisão: desenvolvimento, validação ou teste.

A rotulagem de casos ambíguos deve ser revisada por duas pessoas ou por uma pessoa com adjudicação registrada. O avaliador visual não pode produzir o próprio ground truth.

Não versionar imagens de terceiros no Git sem autorização/licença. Quando o armazenamento do binário não for permitido, manter hash, metadados de referência e instruções de recuperação, reconhecendo que a URL externa pode deixar de funcionar.

### 18.6 Auditoria independente do Neon — estratégia definida

**Decisão:** implementar futuramente uma trilha local estruturada em JSON Lines (`image-audit.jsonl`) durante a execução e exportá-la como artefato do GitHub Actions. A tabela `imagem_auditoria` continua sendo um destino de sincronização quando o Neon estiver disponível, não o único local onde a evidência nasce.

Cada evento deve ser acrescentado ao arquivo local antes de a etapa avançar e conter, no mínimo:

- `schema_version`;
- `event_id` determinístico ou único;
- `execution_id`, `github_run_id`, `github_run_attempt`, `github_sha` e `github_ref`;
- `content_type` e slug;
- `candidate_id`, provedor e ID de ativo;
- consulta e idioma;
- URL de origem normalizada, sem tokens ou parâmetros secretos;
- hash SHA-256 do arquivo avaliado, quando os bytes forem obtidos;
- resultados técnicos, de licença, autoria, semântica, visão e contexto;
- nome/versão do modelo e versão da política;
- decisão e códigos de motivo;
- timestamp UTC.

Não gravar segredos, tokens, cookies, conteúdo integral de artigos, dados pessoais ou binários de imagem no JSONL. O hash e os metadados devem permitir correlação sem redistribuir indevidamente material protegido.

**Fluxo operacional proposto:**

1. Criar o arquivo no diretório temporário do runner no início da execução.
2. Acrescentar cada evento imediatamente após a decisão correspondente.
3. Calcular SHA-256 do arquivo final e incluir o digest no resumo da execução.
4. Antes do publisher, fazer upload do relatório de decisões de candidatos como artefato identificado por workflow, run ID e attempt, usando `actions/upload-artifact`. Esse checkpoint deve conter a decisão de imagem e seu digest SHA-256.
5. O publisher só pode avançar após confirmação do upload do artefato de auditoria; se o upload falhar, bloquear publicação e registrar `audit_export_failed`.
6. Usar uma etapa de finalização com condição `always()` para tentar exportar um segundo relatório de encerramento/diagnóstico, inclusive quando uma etapa anterior falhar. Esse relatório não substitui o checkpoint pré-publicação.
7. Manter logs estruturados no stdout como segundo canal de diagnóstico.
8. Quando o Neon estiver disponível, sincronizar os eventos para `imagem_auditoria` por `event_id`, com operação idempotente.
9. Não considerar o simples log de erro do banco como substituto da decisão detalhada de cada candidato.

Documentação oficial:
- https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts
- https://docs.github.com/en/actions/tutorials/store-and-share-data

### 18.7 Retenção e limites da auditoria

Artefatos e logs do GitHub Actions são independentes do Neon, mas não constituem arquivo permanente por padrão.

- A documentação do GitHub informa retenção padrão de 90 dias.
- Para repositórios públicos, o limite documentado é de até 90 dias; para privados, pode chegar a 400 dias, sujeito às políticas da organização/empresa.
- A exclusão da execução do workflow também remove os artefatos associados.
- O upload retorna digest SHA-256, útil para verificar integridade do artefato baixado.
- A retenção consome armazenamento de Actions e pode estar sujeita às cotas/plano do repositório.

Consequentemente, esta arquitetura garante uma trilha independente do Neon dentro da janela de retenção configurada, não preservação perpétua. Antes de produção, verificar visibilidade do repositório, política efetiva de retenção e limites de armazenamento. Para retenção além da janela disponível, será necessária decisão separada sobre arquivo durável; não presumir que um serviço gratuito ou armazenamento ilimitado exista.

Se o runner terminar abruptamente ou o próprio GitHub Actions estiver indisponível, nenhum artefato poderá ser garantido. Nesses casos, o resultado deve ser classificado como evidência incompleta e nunca como validação aprovada.

### 18.8 Política de bloqueio ligada à auditoria

- Se a gravação local do evento falhar, o candidato não recebe aprovação.
- Se o Neon falhar, os eventos já escritos localmente permanecem disponíveis para tentativa de upload; a falha continua classificada como infraestrutura.
- Se o upload do checkpoint de auditoria falhar, registrar explicitamente `audit_export_failed` e bloquear publicação; não afirmar que a evidência foi arquivada.
- A publicação só pode prosseguir quando o gate de imagem tiver uma decisão aprovada e o artefato de auditoria pré-publicação tiver sido confirmado pelo GitHub Actions.
- Se a publicação depender do Neon para persistência e o Neon responder 402, a publicação permanece bloqueada, mesmo que o relatório de imagem tenha sido produzido e exportado.
- A sincronização posterior com Neon não pode duplicar eventos nem alterar decisões já tomadas; correções devem gerar novo evento referenciando o anterior.

### 18.9 Decisões fechadas e pendências remanescentes

| Tema | Decisão nesta revisão | Estado |
|---|---|---|
| Primeiro modelo visual a avaliar | Google SigLIP 2 Base | Candidato definido; benchmark pendente |
| Uso local de Jina CLIP v2 | Não adotar como padrão devido à licença CC BY-NC 4.0 do checkpoint | Decisão de arquitetura |
| Uso local de NLLB-CLIP-SigLIP | Não adotar como padrão devido à licença CC BY-NC 4.0 | Decisão de arquitetura |
| Português brasileiro | Exigir medição direta no benchmark | Pendente de evidência |
| Limiar numérico | Calibrar em dataset rotulado, sem valor arbitrário pré-fixado | Pendente de benchmark e aprovação editorial |
| Inferência | Começar por avaliação local/CPU; medir runner antes de escolher runtime final | Pendente de medição |
| Auditoria fora do Neon | JSONL local + artefato GitHub Actions + logs estruturados | Estratégia definida |
| Retenção permanente | Não garantida pelos artefatos Actions; decisão separada se necessário | Pendente de requisito de retenção |

## 19. Referências técnicas consultadas

- Google, model card SigLIP 2 Base: https://huggingface.co/google/siglip2-base-patch16-224
- Paper SigLIP 2: https://arxiv.org/abs/2502.14786
- MTEB, modelos image-text e estimativas publicadas: https://docs.mteb.org/overview/available_models/image_text/
- Jina CLIP v2, modelo/licença: https://jina.ai/models/jina-clip-v2/
- NLLB-CLIP-SigLIP, modelo/licença: https://huggingface.co/visheratin/nllb-clip-base-siglip
- GitHub Actions, workflow artifacts: https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts
- GitHub Actions, upload/retention/digest: https://docs.github.com/en/actions/tutorials/store-and-share-data
- GitHub Actions, políticas de retenção: https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository


---

## 20. Revisão de executabilidade e segurança operacional — 29/12/2026

Esta revisão confronta as decisões anteriores com o código e os workflows consultados na branch `main`, além das especificações públicas dos modelos e dos runners GitHub Actions. Ela não executou benchmark, não alterou código e não habilita o modelo em produção.

### 20.1 Modelo escolhido para o primeiro benchmark

**Decisão fechada para a etapa de avaliação:** manter `google/siglip2-base-patch16-224` como modelo de referência e executar o benchmark em CPU, em runner GitHub-hosted Linux `ubuntu-latest`, usando ambiente Python isolado. Não selecionar Jina CLIP v2 ou NLLB-CLIP-SigLIP para execução local no portal enquanto os checkpoints consultados mantiverem licença CC BY-NC 4.0.

Justificativa baseada em evidência pública e no ambiente atual:

- O model card do SigLIP 2 Base declara Apache 2.0 e indica zero-shot image classification e image-text retrieval como usos previstos.
- O checkpoint específico consultado possui aproximadamente 0,4B parâmetros, tensor F32 e arquivo de pesos de aproximadamente 1,5 GB.
- A publicação técnica descreve a família SigLIP 2 como multilingual vision-language encoders. Isso sustenta a escolha para benchmark multilíngue, mas não comprova desempenho suficiente em português brasileiro.
- O repositório `AdminFreitas/Agente-digitaltech` está público. A documentação atual do GitHub informa que os runners Linux padrão `ubuntu-latest` para repositórios públicos oferecem 4 CPUs, 16 GB RAM e 14 GB SSD; o uso desses runners padrão é gratuito e ilimitado em repositórios públicos.
- Os workflows ativos consultados já usam `ubuntu-latest`. O workflow de Artigos usa Python 3.12 no job de geração; o arquivo `requirements.txt` atual não inclui `torch`, `transformers` ou `onnxruntime`.

**Conclusão de executabilidade:** o tamanho publicado dos pesos cabe, em princípio, no armazenamento e na memória declarados do runner padrão. Portanto, SigLIP 2 Base é uma escolha tecnicamente executável para um benchmark isolado em CPU, sem GPU e sem API paga. Isso não equivale a comprovar que o processo completo (dependências + modelo + imagens + demais tarefas do job) caberá no orçamento operacional, nem informa latência. Essas medidas continuam obrigatoriamente pendentes.

A avaliação deve usar Python 3.12 para espelhar o job de geração de Artigos, em ambiente isolado e com dependências versionadas. Não adicionar dependências pesadas ao `requirements.txt` de produção nesta fase. Fixar o commit/revision do checkpoint, evitando que uma atualização do repositório do modelo altere silenciosamente os resultados.

Não escolher uma variante apenas pelo nome Base ou patch size: conferir sempre o tamanho real do arquivo de pesos, a licença e a configuração do checkpoint. Uma resolução ou patch size diferente não deve ser presumida como redução de memória sem medir os pesos e o processo.

### 20.2 Comparação de alternativas e limites da escolha

| Modelo | Evidência relevante | Decisão |
|---|---|---|
| `google/siglip2-base-patch16-224` | Apache 2.0; zero-shot e image-text retrieval; família multilíngue; pesos F32 de ~1,5 GB | Primeiro benchmark local em CPU |
| `jinaai/jina-clip-v2` | 94 idiomas listados no model card; checkpoint local CC BY-NC 4.0; uso comercial indicado via API/serviços próprios da Jina | Não usar checkpoint local como padrão comercial gratuito |
| `visheratin/nllb-clip-base-siglip` | Model card declara 201 idiomas/Flores-200 e licença CC BY-NC 4.0 | Não usar como padrão local comercial |

A decisão não afirma que SigLIP 2 seja mais preciso que Jina ou NLLB-CLIP em português. A seleção é por compatibilidade de licença, possibilidade de execução local e adequação funcional para o benchmark. Se falhar nos critérios editoriais ou operacionais, deve ser reaberta a seleção; não flexibilizar os gates para manter o modelo escolhido.

### 20.3 Plano mínimo de medição operacional

O benchmark isolado deverá registrar, sem extrapolar resultados:

1. Tempo e bytes do download do checkpoint e dependências.
2. Memória máxima residente do processo durante carregamento e inferência.
3. Tempo de carregamento frio e inferência por imagem.
4. Throughput em CPU com o número real de candidatos por pauta.
5. Latência p50, p95 e pior caso observados, com tamanho de amostra.
6. Tempo total do job, comparado ao timeout vigente.
7. Falhas de instalação, download, cache, processamento e inferência.
8. Diferença de resultados entre execução repetida com o mesmo checkpoint, processor e prompts.

Não publicar médias de latência sem tamanho da amostra, configuração do runner, quantidade/resolução das imagens e estado do cache. O benchmark de desempenho não substitui o benchmark editorial rotulado da seção 7.

### 20.4 Auditoria JSONL: ajuste obrigatório para repositório público

**Decisão fechada:** o artefato de auditoria exportado pelo GitHub Actions deve ser considerado público. A documentação do GitHub determina que pessoas com acesso de leitura ao repositório podem baixar artefatos; como este repositório é público, não se deve presumir confidencialidade do artefato.

Consequências para o schema do JSONL:

- Manter `execution_id`, run ID/attempt, SHA/ref, `candidate_id`, provedor, identificador público do ativo, hash SHA-256, domínio de origem, licença, dimensões, resultados técnicos, versão do modelo/policy, scores e reason codes.
- Usar referência opaca para o conteúdo (`content_ref`) em vez de título editorial, corpo, briefing ou slug ainda não publicado.
- Não exportar consulta original, prompts completos, texto integral de metadados de terceiros, conteúdo editorial não publicado, tokens, cookies, cabeçalhos de autenticação ou parâmetros secretos de URL.
- Para reproduzir a decisão, registrar IDs/versionamento de consulta e prompt, conceitos normalizados e scores por prompt; não é necessário expor o texto privado do briefing no artefato público.
- Sanitizar URLs, preservando somente o que for necessário para localizar a origem pública e verificar a licença. Remover query strings e fragmentos que possam conter tokens, IDs de sessão ou dados pessoais.
- Se uma investigação exigir detalhes editoriais não publicáveis, o artefato GitHub não poderá ser o repositório desses detalhes. Será necessária decisão separada por armazenamento privado com controle de acesso, ou mudança de visibilidade do repositório. Não contornar a restrição inserindo esses dados em logs.

O arquivo local pode conter detalhes transitórios necessários durante o processamento, mas a etapa de exportação deve gerar uma projeção pública sanitizada. O publisher deve depender do sucesso da exportação sanitizada e do digest retornado, não da inclusão de conteúdo editorial sensível no artefato.

### 20.5 Integridade e idempotência da trilha

- Cada evento deve ter `event_id` estável e idempotente para permitir reenvio/sincronização sem duplicação.
- Cada evento deve ser associado a `execution_id`, `github.run_id`, `github.run_attempt`, `github.sha` e `github.ref`.
- A escrita local deve detectar erro de I/O; evento não persistido localmente significa candidato não aprovado.
- Ao fechar o JSONL, calcular SHA-256 e registrar tamanho, quantidade de eventos e digest no manifesto de execução.
- O upload do artefato deve ocorrer antes do publisher. A etapa de publicação só pode avançar após o passo de upload terminar com sucesso e o digest estar disponível no resumo da execução.
- A etapa final com `always()` continua sendo tentativa de diagnóstico, não prova de que um runner encerrado abruptamente exportou a evidência.
- A sincronização posterior com Neon deve usar `event_id` como chave idempotente. A falha do Neon não invalida o artefato já exportado, mas também não autoriza publicação se a persistência editorial obrigatória depender do banco.
- O artefato tem retenção limitada e é público; não deve ser tratado como backup permanente nem como arquivo privado.

### 20.6 Confronto com a implementação atual

Na linha de base consultada:

- `services/image_audit.py` grava diretamente em `imagem_auditoria` e trata indisponibilidade do banco como best effort; seus próprios logs informam que o fluxo continua. Portanto, o comportamento atual não satisfaz o gate de auditoria pré-publicação descrito nesta especificação.
- `services/capa_original_service.py` usa Pillow para validar bytes, formato e dimensões; isso não avalia o conteúdo semântico dos pixels.
- `services/imagem_service.py` encaminha a busca principal para `radar.images.buscar_imagem_item`, que utiliza normalização e correspondência textual/canônica. O módulo também contém helpers de provedores com seleção aleatória de resultados; o caminho efetivamente usado por cada fluxo deve ser confirmado durante a refatoração, antes de atribuir o comportamento de um helper a todos os fluxos.
- `radar/images.py` é descrito no código como serviço compartilhado por Radar, Artigos e Notícias e implementa correspondência textual/canônica; não foi encontrada integração do SigLIP 2 ou outro encoder visual na linha de base consultada.
- `requirements.txt` não contém atualmente PyTorch, Transformers ou ONNX Runtime. A instalação dessas dependências deve ficar restrita ao benchmark isolado até que custo operacional e compatibilidade sejam medidos.

**Implicação:** o benchmark visual e a auditoria independente são capacidades novas ainda não implementadas. A existência de verificações textuais, Pillow e eventos no banco não pode ser apresentada como comparação visual real nem como trilha independente do Neon.

### 20.7 Estado das decisões após o confronto

| Decisão | Escolha técnica | Evidência ainda pendente |
|---|---|---|
| Modelo de referência | SigLIP 2 Base patch16-224, execução local em CPU no runner padrão | Benchmark PT-BR/EN, memória real, latência e impacto no job |
| Runtime do benchmark | Ambiente Python isolado, alinhado a Python 3.12 do job de geração | Compatibilidade e versões exatas das dependências |
| Limiar visual | Calibração em conjunto rotulado, sem score pré-fixado | Dataset, política de risco editorial e métricas |
| Auditoria independente | JSONL local + projeção sanitizada como artefato GitHub Actions + stdout estruturado | Testes de falha de I/O/upload, retenção e validação do schema |
| Confidencialidade | Artefato GitHub tratado como público | Se houver necessidade de detalhes privados, selecionar armazenamento privado separado |

### Referências adicionais da revisão

- SigLIP 2 Base model card e arquivo de pesos: https://huggingface.co/google/siglip2-base-patch16-224
- Publicação técnica SigLIP 2: https://arxiv.org/abs/2502.14786
- Jina CLIP v2, idiomas e licença do checkpoint: https://huggingface.co/jinaai/jina-clip-v2
- NLLB-CLIP-SigLIP, idiomas e licença: https://huggingface.co/visheratin/nllb-clip-base-siglip
- GitHub-hosted runners: https://docs.github.com/en/actions/reference/runners/github-hosted-runners
- Workflow artifacts e acesso/armazenamento: https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts
- Download de artifacts por pessoas com acesso de leitura: https://docs.github.com/en/actions/how-tos/manage-workflow-runs/download-workflow-artifacts
- Retenção de artifacts: https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/enabling-features-for-your-repository/managing-github-actions-settings-for-a-repository

---

## 21. Fechamento da revisão documental e contratos — 29/12/2026

Esta seção complementa e, nos pontos indicados, prevalece sobre as seções anteriores. A conferência foi feita contra os módulos e workflows da branch \`main\` consultada nesta revisão. Nenhum código, workflow, schema, dado do Neon ou publicação foi alterado.

### 21.1 Correção da sequência de execução

A sequência da seção 4.2 deve ser lida da seguinte forma, para corresponder aos pipelines existentes:

1. Em execução automática, recuperar pendências elegíveis e consultar a disponibilidade da cota diária. A consulta é pré-checagem e não consome a reserva.
2. Pesquisar pauta e reunir evidências.
3. Validar suficiência, qualidade e independência das fontes.
4. Redigir e revisar o conteúdo.
5. Buscar e validar a imagem, incluindo licença, atribuição, integridade e relevância.
6. Executar a validação editorial final.
7. Somente depois dos gates anteriores, efetuar a reserva transacional da cota e criar o journal nos fluxos que utilizam \`automatic_publication_runs\`.
8. Persistir o conteúdo e vincular o registro ao journal, quando aplicável.
9. Publicar no repositório do portal e confirmar o resultado.
10. Executar SEO/AEO pós-gate e distribuição em fluxos desacoplados.

Isso reflete o código consultado: Artigos, Notícias e Investigação fazem a reserva efetiva e chamam \`iniciar_execucao\` depois da validação da imagem. O Radar possui reserva própria. Não antecipar a reserva para antes da geração apenas para fazer o código coincidir com um desenho genérico.

### 21.2 Os quatro ajustes operacionais

#### 1. Identidade idempotente dos eventos — decisão fechada

O \`event_id\` será o SHA-256 de um JSON canônico UTF-8, com chaves ordenadas e separadores compactos, contendo:

- \`schema_version\`;
- \`execution_id\`;
- \`candidate_id\`;
- \`stage\`;
- \`event_type\`;
- \`event_revision\`.

O \`candidate_id\` deve ser estável dentro da execução e derivado do provedor e do ID do ativo. Se o provedor não fornecer ID estável, usar a URL de origem normalizada; após o download, registrar também o SHA-256 dos bytes. Não incluir tokens, query strings, títulos, briefing ou outros dados sensíveis na chave.

Repetir a mesma escrita com a mesma revisão deve produzir o mesmo \`event_id\`. Uma nova avaliação com mudança de entrada, modelo, versão, política ou decisão deve incrementar \`event_revision\` e gerar novo evento append-only. A sincronização no Neon deve usar \`event_id\` como chave de idempotência.

#### 2. Retenção — decisão fechada para a primeira fase

Solicitar \`retention-days: 90\` no upload do artefato do GitHub Actions. A retenção efetiva será limitada pela configuração do repositório/organização e poderá ser menor; a expiração ou exclusão da execução remove a evidência hospedada.

A primeira implementação não criará arquivo externo permanente. A trilha independente do Neon fica garantida somente dentro da janela efetiva do artefato e dos logs. Se houver requisito de retenção superior a 90 dias, será necessária decisão separada sobre armazenamento durável, acesso, custo e privacidade antes de implementar.

#### 3. Critério de aceitação do benchmark — método fechado; valores aguardam aprovação editorial

Não definir agora números para score, taxa máxima de falsos positivos ou precisão mínima. Antes de abrir o conjunto de teste reservado, o responsável editorial deverá aprovar:

- \`FP_max\`: taxa máxima aceitável de falsos positivos;
- \`precision_min\`: precisão mínima de aprovação.

O limiar do modelo será escolhido somente no conjunto de validação. O conjunto de teste será usado uma única vez para avaliação final, sem recalibração. O relatório deverá apresentar matriz de confusão, tamanho da amostra e intervalos de confiança de 95% pelo método de Wilson. A aprovação exige, no conjunto de teste, limite superior do intervalo de confiança da taxa de falsos positivos não superior a \`FP_max\` e limite inferior do intervalo de confiança da precisão não inferior a \`precision_min\`.

Os resultados devem ser discriminados por idioma e categoria editorial sempre que houver amostra suficiente. Segmento sem amostra suficiente é inconclusivo, nunca aprovado por extrapolação da média global. Se nenhum limiar atender aos critérios aprovados, o modelo não poderá avançar para produção.

#### 4. Limite de candidatos e orçamento de execução — método fechado; números aguardam medição

A implementação deverá ter dois limites independentes e configuráveis por item:

- \`IMAGE_MAX_CANDIDATES_PER_ITEM\`: máximo absoluto de candidatos que podem chegar à avaliação;
- \`IMAGE_SEARCH_BUDGET_SECONDS_PER_ITEM\`: tempo máximo total de busca, download e avaliação por item.

O orçamento deve valer globalmente entre consultas e provedores, não ser reiniciado em cada adaptador. Ao atingir qualquer limite, encerrar a busca com estado explícito de orçamento esgotado; nunca converter interrupção em aprovação.

Não fixar valores numéricos antes de medir os provedores e o avaliador no runner real. Usar latência p50/p95, falhas por provedor, volume real de candidatos, resolução/tamanho dos arquivos e margem necessária para as demais etapas. Os jobs consultados têm timeout total de 45 minutos para geração de Notícias e Artigos e 30 minutos para Radar; esses valores são limites do job completo, não orçamento exclusivo de imagem.

**Importante:** \`radar.images.MAX_VISUAL_ITEMS = 8\` limita a quantidade de itens visuais de uma atualização do Radar. Não limita candidatos por item e não pode ser reutilizado como se fosse esse controle.

### 21.3 Matriz de contratos conferidos na linha de base

Os contratos da seção 5 são interfaces-alvo. Os módulos atuais ainda não fornecem todos os campos, garantias ou retornos propostos.

| Módulo/fluxo | Contrato observado na linha de base | Ajuste necessário na implementação futura |
|---|---|---|
| \`services/image_audit.py\` | \`registrar_evento_imagem(evento, slug, estado, detalhes, artigo_id)\`; retorna \`None\`; grava somente em \`imagem_auditoria\`; ausência de banco ou erro de escrita é best effort e não bloqueia o fluxo. | Criar contrato de auditoria que receba contexto de execução/candidato, grave JSONL local antes de avançar e propague falha de I/O. Neon passa a ser destino de sincronização. |
| \`services/capa_original_service.py\` | \`criar_capa_artigo(slug, titulo, tema, categoria)\` retorna dicionário legado com URL pública, fonte, licença, autoria, crédito, alt e dimensões. Eventos atuais são de etapa/capa, não uma trilha completa de cada candidato. | Propagar contexto de execução e decisões por candidato por meio de adaptador; não exigir que os módulos consumidores manipulem diretamente o arquivo JSONL. |
| \`services/imagem_service.py\` | \`buscar_imagem_capa(..., validador=None)\` usa até quatro consultas centrais e depois tenta Pixabay em até quatro consultas. Converte o resultado aprovado para o dicionário legado de capa. | Normalizar e auditar candidatos individualmente; aplicar limite global por item sobre consultas e provedores. |
| \`radar/images.py\` | \`buscar_imagem_item(nome, consulta, http_get, validar_url, validador)\` consulta Openverse, ordena candidatos por evidência textual/dimensões, testa URLs e usa Commons/Pexels como alternativas. | Manter a linha de base textual identificada, adicionar limites globais por item e integrar o avaliador visual somente após benchmark. |
| \`radar/images.py\` — adaptador Radar | \`buscar_imagens_radar(itens)\` aceita no máximo oito itens visuais por atualização e chama \`criar_capa_artigo\` para cada item. | Não confundir limite de itens Radar com limite de candidatos por imagem. |
| Artigos, Notícias e Investigação | Os três pipelines chamam \`criar_capa_artigo\` antes da reserva efetiva e da criação do journal. A pré-checagem de cota ocorre antes, mas não consome reserva. | Propagar \`execution_id\` desde o orquestrador até o serviço de imagem e o gate final, preservando a ordem transacional existente. |
| Radar | Usa \`buscar_imagens_radar\` e reserva de cota da categoria \`radar\`. \`automatic_publication.TIPOS_VALIDOS\` contém somente \`artigo\`, \`noticia\` e \`investigacao\`. | Ter \`execution_id\` próprio; \`journal_run_id\` deve ser nulo/ausente nesse fluxo até que uma integração explícita seja projetada e aprovada. |
| \`agents/publisher.py\` | \`publicar(db, artigo_id)\` e \`publicar_noticia(db, noticia_id)\` verificam imagem persistida/vinculada, mas não recebem \`image_decision_id\` nem comprovante do artefato JSONL. | O gate de publicação deverá exigir referência verificável da decisão aprovada e do checkpoint de auditoria antes do commit no portal. |
| \`services/daily_publication_limits.py\` | A reserva usa categoria e \`reservation_key\`; estados \`reserved\`, \`published\` e \`uncertain\` consomem cota. | Não criar contador local substituto nem permitir que auditoria independente contorne a autoridade transacional do banco para publicar. |

#### Contexto de execução e journal

\`execution_id\` será obrigatório em todos os quatro fluxos editoriais. \`journal_run_id\` será opcional porque o Radar não utiliza o journal geral na linha de base. Os campos GitHub de run, attempt, SHA e ref devem ser registrados quando disponíveis; execução local deve continuar identificável sem inventar IDs GitHub.

O contexto não deve ser injetado por variável global mutável. Deve ser passado explicitamente entre orquestrador, serviço de imagem, auditoria e publisher. A adaptação não autoriza migration: a trilha local e o artefato devem funcionar sem nova tabela.

#### Contrato de candidato versus formato legado

O dicionário retornado hoje pelos serviços não equivale ao objeto normalizado da seção 5.2. A implementação deverá introduzir uma fronteira de normalização que preserve metadados originais, evidências e motivo de rejeição; só depois converter o candidato aprovado para o dicionário legado consumido pelos pipelines e repositories.

O validador callback atual não substitui o avaliador visual. A ordenação textual/dimensional de candidatos também não deve ser descrita como comparação de pixels.

### 21.4 Pendências que permanecem deliberadamente abertas

1. Valores de \`FP_max\` e \`precision_min\`: exigem decisão explícita do responsável editorial, antes do teste reservado.
2. Valores de \`IMAGE_MAX_CANDIDATES_PER_ITEM\` e \`IMAGE_SEARCH_BUDGET_SECONDS_PER_ITEM\`: exigem medição no runner e nos provedores reais.
3. Lista final de licenças aceitas e regras de atribuição: exige aprovação editorial/licencial.
4. Retenção além de 90 dias: fora do escopo da primeira fase e só necessária se houver requisito de arquivo durável.
5. Representação de conteúdo recuperável sem imagem e reconciliação de estados indeterminados: precisam ser validadas contra os modelos e transações atuais antes de qualquer mudança de schema.

Essas pendências não impedem aprovar a arquitetura como referência documental. Impedem, porém, declarar benchmark aprovado ou autorizar integração do avaliador visual em produção.

**Limite desta revisão:** nenhuma alteração em código, workflow, migration, Neon, branch \`main\`, execução agendada, publicação ou deploy foi realizada.

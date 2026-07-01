# Documento de Requisitos Funcionais - Pipeline Clinico

## 1. Visao Geral

O projeto `pipe/` implementa uma pipeline clinica baseada em LangGraph para transformar texto livre de prontuario em dados clinicos processados. O fluxo atual recebe texto clinico bruto, segmenta o conteudo, anonimiza informacoes sensiveis, classifica trechos por categoria clinica/FHIR, normaliza abreviacoes, extrai conceitos medicos, busca codigos SNOMED CT e persiste o estado final da execucao.

A solucao tambem expoe uma API FastAPI para autenticacao, disparo assíncrono da pipeline, consulta de status, historico de threads, favoritos, detalhes de execucao e eventos de debug.

## 2. Objetivos Funcionais

- Permitir que um usuario envie texto clinico livre para processamento.
- Proteger dados sensiveis por anonimização antes das etapas semanticas.
- Dividir prontuarios em blocos e chunks clinicos rastreaveis.
- Classificar cada chunk em categorias clinicas compativeis com organizacao FHIR.
- Normalizar siglas, abreviacoes e titulos clinicos.
- Extrair conceitos clinicos padronizados para posterior codificacao.
- Mapear conceitos relevantes para SNOMED CT.
- Persistir resultado consolidado e detalhes por chunk.
- Disponibilizar status, historico e debug de execucoes para acompanhamento e revisao.

## 3. Atores

- Usuario clinico: envia textos de prontuario, consulta processamentos e acessa historico.
- Sistema frontend: consome endpoints de autenticacao, processamento, status e historico.
- Pipeline LangGraph: executa as etapas clinicas em sequencia.
- Servicos de IA: realizam segmentacao assistida, anonimização, normalizacao, classificacao e extracao de conceitos.
- Banco de dados operacional: armazena usuarios, execucoes, chunks, debug e preferencias.
- Banco vetorial SNOMED: permite busca semantica de conceitos SNOMED CT.

## 4. Fluxo Funcional Principal

1. O usuario autentica-se na API.
2. O usuario envia um texto clinico para `/chat`.
3. A API normaliza o `session_id`, cria o status inicial e dispara a pipeline em background.
4. A pipeline executa as etapas: `preprocess`, `anonymize`, `segment`, `categorize`, `normalize`, `concepts`, `structure`, `snomed` e `fhir`.
5. O frontend acompanha o andamento por `/pipeline/status`.
6. Ao finalizar, o sistema persiste o estado final e os chunks processados.
7. O usuario consulta resultado, historico, detalhes da thread e eventos de debug.

## 5. Requisitos Funcionais

### RF-001 - Autenticacao de Usuario

O sistema deve permitir login por email e senha no endpoint `/auth/login`.

Critérios:

- Validar obrigatoriedade de `email` e `password`.
- Rejeitar credenciais invalidas com erro 401.
- Rejeitar usuario inativo com erro 403.
- Retornar dados publicos do usuario autenticado: `id`, `name`, `crm`, `email` e `photoDataUrl`.
- Suportar autenticacao por PostgreSQL, SQLite local ou modo local falso conforme variaveis de ambiente.

### RF-002 - Envio de Texto Clinico para Processamento

O sistema deve receber texto clinico livre pelo endpoint `/chat`.

Critérios:

- Exigir o campo `input`.
- Aceitar `session_id` e `user_id`.
- Normalizar o `session_id` removendo espacos e limitando seu tamanho.
- Recusar novo processamento para a mesma sessao quando uma pipeline ja estiver em execucao.
- Retornar resposta 202 informando se a pipeline foi iniciada ou se ja estava em andamento.

### RF-003 - Execucao Assincrona da Pipeline

O sistema deve executar a pipeline clinica em background para nao bloquear a requisicao HTTP.

Critérios:

- Criar uma tarefa assíncrona por sessao.
- Remover a tarefa da lista de execucoes ativas ao terminar.
- Tentar novamente em caso de rate limit da OpenAI, respeitando limite configuravel.
- Marcar a execucao como concluida ou com erro.

### RF-004 - Pre-processamento do Texto

O sistema deve validar e preparar o texto clinico bruto antes das etapas semanticas.

Critérios:

- Rejeitar texto vazio.
- Segmentar o texto em linhas.
- Compactar multiplas linhas vazias consecutivas.
- Agrupar linhas em blocos clinicos usando IA.
- Aplicar fallback deterministico por titulos estruturais quando a IA falhar ou retornar vazio.
- Garantir ao menos um bloco para continuidade da pipeline.

### RF-005 - Anonimizacao de PHI

O sistema deve anonimizar dados sensiveis presentes nos blocos clinicos.

Critérios:

- Processar cada bloco individualmente.
- Substituir informacoes sensiveis por tokens anonimizados.
- Manter um `phi_map` global da execucao.
- Gerar `clinical_text` a partir dos blocos anonimizados.
- Em caso de falha da IA, preservar o texto original para nao interromper a pipeline e registrar mapa vazio.

### RF-006 - Segmentacao em Chunks

O sistema deve converter blocos anonimizados em chunks clinicos rastreaveis.

Critérios:

- Remover ou substituir tags de PHI antes de criar chunks.
- Usar chunking recursivo para limpeza e normalizacao de quebras.
- Usar chunking semantico quando habilitado e disponivel.
- Aplicar fallback recursivo quando o chunking semantico falhar.
- Atribuir `id`, `paragrafo`, `raw`, `anon`, `status` e campos de processamento a cada chunk.

### RF-007 - Classificacao Clinica dos Chunks

O sistema deve classificar cada chunk em uma categoria clinica.

Critérios:

- Classificar chunks com conteudo anonimo.
- Usar categorias: `Clinical`, `Diagnostics`, `Medications`, `Workflow`, `Financial`, `Clinical Reasoning` e `Non-Clinical`.
- Armazenar a categoria em `clinical_category`.
- Atualizar o status do chunk para `categorized`.

### RF-008 - Normalizacao de Termos Medicos

O sistema deve expandir siglas e abreviacoes medicas em titulos e conteudo dos chunks.

Critérios:

- Aplicar dicionario medico interno quando houver correspondencia direta.
- Usar IA para expansao contextual quando necessario.
- Preservar valores numericos, simbolos e termos ja escritos por extenso.
- Atualizar `paragrafo`, `normalized` e `status`.

### RF-009 - Extracao de Conceitos Clinicos

O sistema deve extrair termos clinicos padronizaveis dos chunks relevantes.

Critérios:

- Executar extracao apenas para categorias `Clinical` e `Diagnostics`.
- Usar texto normalizado como entrada.
- Retornar ate um limite configurado de termos por chunk.
- Usar fallback `Clinical finding (finding)` quando nao houver saida valida.
- Armazenar termos em `concepts_text`.

### RF-010 - Codificacao SNOMED CT

O sistema deve mapear conceitos clinicos extraidos para codigos SNOMED CT.

Critérios:

- Separar conceitos por linha.
- Limpar numeracao textual antes da busca.
- Buscar candidatos em banco vetorial SNOMED.
- Gerar mapeamento final com `code`, `display` e `full`.
- Usar codigo fallback quando nao houver candidato.
- Armazenar os resultados em `primary_snomed.codings` e `primary_snomed.count`.

### RF-011 - Estruturacao Clinica

O sistema deve estruturar os chunks em representacoes clinicas intermediarias antes da geracao FHIR.

Critérios necessarios:

- Preencher `fhir_structured` em cada chunk com dados clinicos extraidos.
- Diferenciar estrutura de observacoes, condicoes, medicamentos, procedimentos, planos e historico familiar.
- Preservar referencia ao texto original anonimo, texto normalizado, categoria e codigos SNOMED.
- Registrar erros por chunk sem interromper toda a execucao.

Observacao: no codigo atual, a etapa `structure` existe, mas ainda retorna o estado sem transformacoes.

### RF-012 - Geracao de Recursos FHIR

O sistema deve gerar recursos FHIR a partir dos chunks estruturados e codificados.

Critérios necessarios:

- Converter categorias clinicas em tipos de recurso FHIR adequados.
- Gerar recursos como `Condition`, `Observation`, `Procedure`, `MedicationStatement`, `FamilyMemberHistory`, `CarePlan`, `Patient` ou `Basic`, conforme aplicavel.
- Aplicar status padrao para recursos que exigem status.
- Incluir codigos SNOMED CT nos campos de codificacao quando disponiveis.
- Agregar recursos em `fhir_bundle`.
- Manter rastreabilidade entre recurso FHIR e chunk de origem.

Observacao: no codigo atual, a etapa `fhir` persiste o estado, mas nao gera efetivamente `fhir_bundle`.

### RF-013 - Persistencia do Resultado

O sistema deve persistir a execucao final da pipeline.

Critérios:

- Suportar PostgreSQL quando `DB_LIVE=true`.
- Suportar SQLite local quando `DB_LIVE=false`.
- Persistir dados consolidados em `pipeline_runs`.
- Persistir detalhes por chunk em `pipeline_chunks`.
- Salvar `session_id`, `user_external_id`, texto bruto, texto anonimizado, bundle FHIR e estado final.
- Retornar erro funcional caso a persistencia falhe.

### RF-014 - Consulta do Ultimo Resultado

O sistema deve permitir recuperar o ultimo estado persistido.

Critérios:

- Disponibilizar endpoint `/pipeline/latest`.
- Permitir filtro opcional por `session_id`.
- Reconstruir chunks a partir de `pipeline_chunks`.
- Usar fallback de debug quando nao houver estado persistido e houver resultado em debug.
- Retornar 404 quando nao houver resultado para a sessao.

### RF-015 - Status e Progresso da Pipeline

O sistema deve informar status em tempo quase real por sessao.

Critérios:

- Disponibilizar endpoint `/pipeline/status`.
- Informar `status`, `stage`, `action`, `progress`, `error`, `updated_at` e `trace`.
- Calcular progresso com base na ordem das etapas.
- Registrar status `idle`, `running`, `completed` e `error`.

### RF-016 - Rastreamento e Debug de Execucoes

O sistema deve registrar eventos de debug por execucao.

Critérios:

- Criar uma entrada em `pipeline_debug_runs` ao iniciar processamento.
- Registrar eventos por etapa e por operacao em `pipeline_debug_events`.
- Armazenar duracao, status, erro e metadados.
- Disponibilizar endpoints `/pipeline/debug/latest`, `/pipeline/debug/runs` e `/pipeline/debug/events`.
- Permitir consulta por `session_id`, `run_id`, paginação e limites.

### RF-017 - Historico de Threads

O sistema deve listar e detalhar threads de processamento por usuario.

Critérios:

- Disponibilizar endpoint `/threads`.
- Exigir `user_id`.
- Suportar paginação por `limit` e `offset`.
- Permitir filtro por favoritos.
- Retornar preview do texto, data de criacao, status, dono e flags de processamento.
- Disponibilizar endpoint `/threads/{thread_id}` para detalhes.

### RF-018 - Favoritos e Exclusao de Threads

O sistema deve permitir ao usuario gerenciar threads.

Critérios:

- Permitir favoritar ou desfavoritar thread por `/threads/{thread_id}/favorite`.
- Exigir `user_id` e `thread_id`.
- Permitir exclusao de thread por `/threads/{thread_id}`.
- Garantir que a operacao seja feita no escopo do usuario informado.

### RF-019 - Streaming de Execucao

O sistema deve oferecer endpoint de streaming para acompanhar a execucao do grafo.

Critérios:

- Disponibilizar endpoint `/stream`.
- Receber `session_id` e `input`.
- Emitir eventos Server-Sent Events durante a execucao.
- Emitir evento final `done`.

### RF-020 - Consulta de Uso do Banco

O sistema deve expor diagnostico basico das tabelas usadas.

Critérios:

- Disponibilizar endpoint `/db/usage`.
- Informar tabelas conhecidas, finalidade e endpoints consumidores.
- Informar existencia e quantidade de linhas quando conectado ao banco.

## 6. Modelo de Dados Funcional

### Estado da Pipeline

O estado funcional da pipeline deve conter, no minimo:

- `clinical_text_raw`: texto clinico original recebido.
- `clinical_text`: texto apos anonimização.
- `session_id`: identificador da sessao/thread.
- `user_id`: identificador externo do usuario, quando informado.
- `blocos`: blocos clinicos detectados.
- `phi_map`: mapa de tokens anonimizados.
- `chunks`: lista de chunks processados.Me ajude a 
- `fhir_bundle`: bundle FHIR final.
- `processing_metadata`: metadados de processamento e persistencia.

### Chunk Clinico

Cada chunk deve conter, no minimo:

- `id`: identificador sequencial.
- `paragrafo`: titulo ou bloco de origem.
- `raw`: conteudo bruto do bloco de origem.
- `anon`: conteudo anonimo segmentado.
- `normalized`: conteudo normalizado.
- `clinical_category`: categoria clinica.
- `concepts_text`: conceitos extraidos.
- `fhir_structured`: estrutura intermediaria para FHIR.
- `primary_snomed`: codificacoes SNOMED.
- `status`: status do processamento do chunk.
- `error`: erro especifico do chunk, quando houver.

## 7. Requisitos de Integracao

- O sistema deve exigir `OPENAI_API_KEY` para etapas baseadas em LLM.
- O sistema deve usar modelo configuravel por `ANON_MODEL` ou `MODEL`.
- O sistema deve usar `DATABASE_URL_PIPELINE` para PostgreSQL operacional.
- O sistema deve usar `SQLITE_DB_PATH` para banco local quando aplicavel.
- O sistema deve usar `DATABASE_URL_VECTOR` para busca vetorial SNOMED.
- O sistema deve permitir habilitar/desabilitar chunking semantico por `USE_SEMANTIC_CHUNKER`.
- O sistema deve permitir configurar tentativas em rate limit por `PIPELINE_RATE_LIMIT_MAX_ATTEMPTS`.

## 8. Pendencias Funcionais Necessarias

- Implementar a etapa `structure` para preencher `fhir_structured`.
- Implementar a geracao real de recursos FHIR e do `fhir_bundle`.
- Definir criterios de qualidade para aceitar/rejeitar mapeamentos SNOMED.
- Definir politica de revisao humana para resultados clinicos sensiveis.
- Definir modelo de permissao para garantir que usuarios so acessem suas proprias threads.
- Definir contrato de resposta completo para `/threads/{thread_id}` conforme necessidade do frontend.
- Definir estrategia de tratamento de PHI para impedir reidentificacao indevida pelo `phi_map`.

## 9. Fora de Escopo deste Documento

- Requisitos nao funcionais detalhados de seguranca, privacidade, disponibilidade e desempenho.
- Validacao regulatoria ou certificacao medica.
- Desenho visual do frontend.
- Politicas clinicas de uso, responsabilidade medica e auditoria legal.

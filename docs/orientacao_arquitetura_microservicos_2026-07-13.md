# Orientação técnica — migração para microsserviços à luz do Guia FHIR Ebers v0.1

> **Natureza deste documento:** orientação/análise para você decidir. Nenhum código foi alterado. Não há implementação aqui — apenas leitura do `Guia de Implementação FHIR Ebers v0.1.pdf`, leitura do estado atual do repositório (`pipe/server/webapp.py`, `pipe/agent/persistence.py`, `pipe/agent/workflow.py`) e recomendações.

## 1. O que o Guia realmente é (e por que isso importa para a arquitetura)

O PDF **não é um documento de infraestrutura** — não fala de API, fila, banco de dados ou frameworks. Ele é um **contrato clínico-semântico**: define o que a Ebers pode/não pode publicar como FHIR, com que evidência, e sob quais regras de polaridade, temporalidade e reconciliação. Mas embora não prescreva tecnologia, ele **impõe restrições arquiteturais fortes** que qualquer decomposição em microsserviços precisa respeitar. É essa parte "técnica implícita" que extraí abaixo, seção por seção do guia.

| Exigência do guia | Seção | Implicação arquitetural direta |
|---|---|---|
| Nota clínica não pode virar FHIR direto; existe uma **camada intermediária obrigatória** (menção → entidade interpretada) | 6.1, 6.3 | Cada estágio de extração precisa persistir sua "menção clínica" com ~30 campos padronizados (`idMencao`, `polaridade`, `statusClinico`, `confiancaExtracao`, `necessitaRevisaoHumana`...). Isso **é** o seu `debug_states` de hoje — só que ele precisa virar um contrato formal entre serviços, não um dump de depuração. |
| **Consolidação é etapa obrigatória antes de publicar FHIR** — "nenhum recurso FHIR definitivo deve ser publicado antes da etapa de consolidação" | 6.11, 6.11.6 (regra normativa) | Existe uma etapa que **não é stateless por nota** — ela precisa comparar a menção atual contra o histórico do paciente. Isso não cabe no modelo "um microsserviço = uma função pura sem estado". |
| **Reconciliação longitudinal** entre notas diferentes do mesmo paciente (mesma condição, mesmo medicamento reaparecendo) | 5.6, 6.11.3 | Exige um serviço com **acesso a todo o histórico do paciente**, não só à nota que está sendo processada agora. Implica um banco relacional próprio para esse serviço (não dá para resolver isso com um cache local por request). |
| **Provenance obrigatória** em todo recurso criado/atualizado + **AuditEvent** para eventos técnicos | 5.4, 6.13 | Todo microsserviço precisa emitir um registro de proveniência rastreável — exatamente o papel que o `debug_states` já cumpre informalmente hoje. |
| **Validação antes da publicação** — recurso que falha na validação fica "interno", pendente ou vai para revisão; não é publicado | 5.11, 6.14 | Precisa existir um **gate explícito** entre "extração/codificação" e "publicação FHIR". *(Achado relevante do relatório de qualidade que fiz sobre os `debug_states` atuais: hoje esse gate não existe de fato — `fhir.json` é idêntico a `snomed.json`, um passthrough sem validação real.)* |
| **Revisão humana** — profissional aprova, rejeita ou corrige uma menção; ação deve ser rastreável | 5.10 | Precisa de um serviço com fila/estado (`pendente`/`aprovada`/`rejeitada`/`corrigida`) e, na prática, uma interface para humano revisar. |
| **Versionamento obrigatório** do modelo/pipeline, carimbado em cada recurso gerado | 5.12, regra normativa 34 | Cada serviço precisa expor sua versão (semver ou hash) e gravá-la junto ao resultado — vira parte do contrato do `debug_states`. |
| Ações de publicação: `criar`, `atualizar`, `manterInterno`, `naoPublicar`, `revisaoObrigatoria`, `vincular`, `corrigir`, `encerrar` (6.5) | 6.5 | Isso é uma **máquina de estados sobre entidades longitudinais**, não um mapeamento 1:1 texto→FHIR. Precisa de um lugar único que decide isso, com transações consistentes. |
| Conflitos clínicos "não devem ser resolvidos por inferência silenciosa" — hierarquia de resolução explícita (6.11.4, 6.11.5) | 6.11.4-5 | Regras de negócio relativamente complexas e **relacionais** (comparar entidade nova com N entidades existentes do paciente) — mais natural em modelo relacional com ORM do que em funções stateless. |

**Conclusão desta seção:** o guia empurra a arquitetura para ter, no mínimo, **dois tipos de serviço muito diferentes**: (a) serviços de **extração/interpretação por nota**, sem necessidade de estado entre notas — hoje é exatamente o que `segment → categorize → normalize → concepts → assertion_detection → snomed` já fazem; e (b) um serviço de **consolidação/reconciliação/publicação** que precisa de estado por paciente, histórico completo e transações — isso **não existe ainda** no pipeline atual (o `fhir.json` de hoje só repete o `snomed.json`, não faz nada do que o §6.11 exige).

## 2. Mapeamento: guia → decomposição em microsserviços

Usando os 4 níveis do guia (Documento-fonte → Menção → Entidade interpretada → Recurso FHIR) e o que já existe no seu pipeline hoje:

| # | Serviço proposto | Corresponde hoje a | Tem estado entre notas? | Natureza |
|---|---|---|---|---|
| 1 | Ingestão / Documento-fonte | `preprocess` + `anonymize` | Não | I/O-bound (LLM p/ anonimização), CRUD simples |
| 2 | Extração de menções | `segment` + `categorize` + `normalize` + `concepts` | Não | I/O-bound (chamadas LLM sequenciais) |
| 3 | Interpretação clínica (polaridade/temporalidade/status) | `assertion_detection` | Não (por nota) | Regras determinísticas + LLM |
| 4 | Normalização terminológica | `snomed` | Não, mas se beneficia de cache/lookup compartilhado | Consulta a terminologia |
| 5 | **Consolidação & Reconciliação Longitudinal** | **Não existe hoje** | **Sim — por paciente** | Regras relacionais, hierarquia de conflito |
| 6 | **Publicação FHIR + Validação** | Hoje é só um passthrough do `snomed.json` | Depende do estado do serviço 5 | Regras de negócio + validação estrutural |
| 7 | Provenance / AuditEvent / Revisão humana | Parcialmente coberto por `processing_metadata` e `requires_human_review` (mas nunca aciona nada) | Sim (log + fila) | Escrita de eventos + workflow |

Os serviços 1–4 são os que já existem e já funcionam no modelo "pipeline em cadeia". Os serviços 5, 6 e 7 são o que o guia exige e que, pelo que vi nos `debug_states`, **ainda não foi construído de verdade** — é o maior gap técnico entre "o que o guia manda" e "o que o pipeline atual entrega".

## 3. Django ou FastAPI?

**Não é uma escolha única para o sistema inteiro — e não precisa ser.** Em uma arquitetura de microsserviços, frameworks diferentes por serviço é o comportamento esperado (cada um resolve seu "bounded context"). A pergunta certa não é "Django ou FastAPI", é **"qual serviço precisa de quê"**.

Contexto que encontrei no repositório atual: o backend já é **FastAPI + LangGraph + LangChain + Pydantic**, com persistência via SQL cru (não ORM) em SQLite/Postgres (`pipe/agent/persistence.py`, tabelas `pipeline_runs`/`pipeline_chunks`). Isso pesa na recomendação abaixo.

| Serviço | Natureza | Recomendação | Por quê |
|---|---|---|---|
| Ingestão / Documento-fonte | CRUD simples + chamada de anonimização | **FastAPI** | Já é o padrão do time; async nativo ajuda porque a anonimização já é uma chamada de LLM por bloco |
| Extração (segment/categorize/normalize/concepts) | Stateless, I/O-bound (várias chamadas de LLM em sequência) | **FastAPI** | LangGraph/LangChain já integram nativamente; Pydantic mapeia bem o esquema de "menção clínica" do §6.3; Django não traria ganho aqui e ainda pagaria o custo do ORM/ORM migrations para algo que não guarda estado relacional próprio |
| Interpretação (assertion_detection) | Stateless por nota, regras + LLM | **FastAPI** | Mesmo raciocínio acima |
| Normalização terminológica (SNOMED/CID) | Serviço de lookup, cadência alta de chamadas | **FastAPI** | Leve, sem necessidade de admin/ORM pesado; cache (Redis) resolve o resto |
| **Consolidação & Reconciliação Longitudinal** | Estado por paciente, múltiplas notas, relações N:N, hierarquia de conflito, evolução do schema ao longo do tempo | **Django (ORM + migrations)** | É exatamente o tipo de problema para o qual o Django foi desenhado: entidades relacionais (`Patient`, `Encounter`, `EntidadeLongitudinal`, relações de conflito), migrations versionadas conforme o guia exige (§5.12), e trigger de regras de negócio consistentes em transação |
| **Publicação FHIR + Validação** | Regras de negócio + validação estrutural + versionamento de perfis | **Django** (ou FastAPI+SQLAlchemy/Alembic, mas Django ganha se for reaproveitar o Admin) | Reaproveita o mesmo banco/ORM do serviço de consolidação; o gate de validação do §6.14 é essencialmente lógica de negócio relacional |
| **Revisão humana (Task, §6.7.19 / §5.10)** | Workflow com estados, fila, interface para humano aprovar/rejeitar/corrigir | **Django (+ Django Admin ou DRF)** | O Django Admin te dá, praticamente de graça, uma tela funcional de revisão com auth e permissões — que o guia exige explicitamente (5.10) e que hoje não existe (o campo `requires_human_review` já aparece nos `debug_states`, mas nunca é consumido por nada) |
| Provenance / AuditEvent | Log append-only, alto volume, escrita simples | **FastAPI** (ou nem framework web — um worker/consumer simples) | É essencialmente "gravar evento", não precisa de Admin nem ORM pesado; pode até compartilhar banco com o serviço de consolidação |

### Se você preferir **um único framework** por simplicidade operacional
É uma opção legítima, principalmente se o time é pequeno e já domina FastAPI. Nesse caso:
- Mantenha **FastAPI em tudo**, inclusive nos serviços 5–7.
- Troque o SQL cru atual por **SQLAlchemy + Alembic** (dá migrations versionadas, que o guia exige) nos serviços com estado.
- Para a revisão humana, você abre mão do Django Admin "de graça" e precisa construir (ou usar algo como FastAPI-Admin/SQLAdmin) uma tela de revisão — custo de desenvolvimento adicional que o Django teria absorvido.
- Vantagem: um único ecossistema de libs, um único padrão de deploy, um único jeito de testar. Menor custo operacional de manter duas stacks.

**Minha recomendação, se tiver que escolher uma linha só:** manter **FastAPI como padrão** (é o que o time já sabe e já está em produção) e **isolar Django apenas nos serviços 5–7** (consolidação, publicação FHIR, revisão humana) — é onde o ORM + Admin do Django paga o próprio custo de manter uma segunda stack. Se o serviço de revisão humana não for prioridade no curto prazo, dá para adiar essa decisão e começar 100% em FastAPI, migrando só quando a dor relacional aparecer.

## 4. `debug_states` por aplicação — como desenhar isso nos microsserviços

Você já tem o hábito certo (cada estágio grava seu estado). O guia reforça exatamente essa prática ao exigir Provenance + modelo interno de menção (§6.3, §6.13) — então **não é uma feature nova, é formalizar o que já existe**. Dois cuidados para quando isso virar múltiplos serviços de fato:

### 4.1 Separe "payload de negócio" de "registro de auditoria"
Hoje, cada `debug_states/*.json` mistura os dois: o estado de negócio (entidades, códigos SNOMED) e informação de depuração (tudo isso dentro do mesmo arquivo, junto com o texto bruto repetido). Em microsserviços, recomendo dois artefatos por chamada:
1. **Payload de saída** (o que segue para o próximo serviço) — só o que o próximo serviço precisa.
2. **Registro `debug_states`/auditoria** (o que fica gravado para rastreabilidade) — mapeia direto para `Provenance` + `AuditEvent` do guia. Sugestão de campos mínimos, com base no que você já tem em `assertion_detection.json` (que já é o mais completo) e na tabela do §6.3 do guia:

```json
{
  "service": "normalize",
  "service_version": "git_sha ou semver",
  "document_id": "...",
  "session_id": "...",
  "started_at": "...",
  "finished_at": "...",
  "input_ref": "ponteiro/hash para a saída do estágio anterior, não o texto inteiro de novo",
  "model_calls": [{"provider": "...", "model": "...", "prompt_version": "...", "tokens": 0}],
  "output_summary": { "...": "só o delta produzido por este serviço" },
  "confidence": 0.0,
  "requires_human_review": false,
  "review_reason": null,
  "errors": []
}
```

### 4.2 Não duplique o texto/estado completo a cada hop
Achado do relatório de qualidade que fiz sobre os `debug_states` atuais: arquivos como `fhir.json` e `snomed.json` têm ~800 KB porque **cada chunk carrega o texto bruto inteiro do documento de novo**. Isso é aceitável hoje porque tudo roda no mesmo processo (LangGraph, um único estado Python passado adiante). Em microsserviços, isso vira **tráfego de rede e custo de storage multiplicados a cada chamada**. Recomendo:
- Cada serviço grava seu próprio `debug_states` referenciando `document_id`/`session_id`, não recopiando o estado inteiro.
- A "visão completa" (equivalente ao que você lê hoje abrindo `fhir.json`) passa a ser **reconstruída sob demanda** por um serviço de agregação — que é, na prática, o "Bundle por documento" que o próprio guia já pede no §6.12 ("uma nota clínica entra → um Bundle de recursos gerados sai"). Ou seja: o guia já sugere a solução para esse problema de duplicação, você só precisa aproveitar o conceito de Bundle também como contrato de agregação de debug/auditoria, não só de FHIR.

### 4.3 Onde persistir
Não como arquivos soltos em pasta local (como é hoje `debug_states/`), e sim em uma tabela/serviço de auditoria compartilhado — pode ser o mesmo banco relacional do serviço de Consolidação/Publicação (item 5–7 da seção 3), já que Provenance/AuditEvent conceitualmente pertencem a essa camada segundo o guia (§6.13).

## 5. Comunicação entre serviços: síncrono ou fila?

- **Serviços 1–4** (ingestão até normalização SNOMED): podem continuar como uma cadeia síncrona request/response — é basicamente o que o LangGraph já orquestra hoje. Migrar isso para chamadas HTTP entre microsserviços é direto.
- **Serviços 5–7** (consolidação, publicação, revisão humana): recomendo **assíncrono via fila** (RabbitMQ/SQS, ou até um padrão *outbox* no próprio banco se a escala do MVP não justificar um broker novo). Motivo: a consolidação depende de dado que não está disponível no momento da chamada (histórico do paciente pode estar sendo escrito por outra nota concorrente) e pode ficar **pendurada esperando revisão humana** por tempo indeterminado — isso não deve travar a thread/request do pipeline de extração.

Fluxo sugerido:
```
Nota → [1 Ingestão] → [2 Extração] → [3 Interpretação] → [4 SNOMED]
                                                              │
                                                     evento "menções prontas"
                                                              ▼
                                          [5 Consolidação/Reconciliação] (estado por paciente)
                                                              │
                                                decisão: criar/atualizar/revisão/não publicar
                                                              ▼
                                    [6 Publicação FHIR + Validação] ──▶ [7 Provenance/Audit]
                                                              │
                                                     (se revisão humana)
                                                              ▼
                                                  [Fila de revisão] → humano decide → volta pro fluxo
```

## 6. Plano de ação sugerido (fases, sem implementar nada agora)

1. **Formalizar o contrato de "menção clínica"** (tabela §6.3 do guia) como schema Pydantic versionado, reaproveitando os campos que `assertion_detection.json` já tem hoje (é o mais próximo do que o guia pede).
2. **Separar fisicamente os serviços stateless** (1–4), mantendo FastAPI, cada um publicando seu `debug_states` no formato enxuto da seção 4.
3. **Construir de fato o serviço de Consolidação/Reconciliação Longitudinal + Publicação FHIR com validação** — hoje isso é o maior gap (o `fhir.json` atual não faz nada disso, é passthrough do `snomed.json`). Esse é o candidato natural a Django.
4. **Implementar Provenance/AuditEvent como serviço transversal** e a fila de Revisão Humana (o campo `requires_human_review` já existe nos dados, só falta algo consumindo).
5. **Escolher o barramento de mensageria** e desenhar o "Bundle por documento" (§6.12) como contrato de agregação — reaproveitável tanto para a saída FHIR quanto para reconstruir a visão de debug completa sem duplicar dados a cada hop.

## 7. O que só você pode decidir (não dá para inferir do guia ou do código)

- Tamanho do time e familiaridade real com Django hoje — se ninguém no time conhece Django, o custo de aprendizado pode não valer a pena para um MVP, mesmo com os argumentos técnicos acima.
- Se a revisão humana (item 7) é prioridade para o MVP ou fica para uma fase 2 — isso muda bastante o peso da recomendação de Django.
- Volume esperado de notas/segundo — em volume baixo, tudo em FastAPI + SQLAlchemy/Alembic também resolve sem perda relevante; a vantagem do Django só compensa o custo de manter duas stacks se a complexidade relacional (item 5) crescer de verdade.

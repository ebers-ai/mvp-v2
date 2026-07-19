# Plano: página de edição de prompts (botão "Prompts" da sidebar)

## O que já existe e onde isso encaixa

- O botão **já está na sidebar**, só sem ação:
  [next-frontend/app/page.tsx:720-723](../next-frontend/app/page.tsx#L720-L723) —
  `<button className="chat-nav-item" type="button"><MessageSquare .../>Prompts</button>`, sem
  `onClick`/`href`. O botão "Dashboard" logo abaixo (linha 724) já mostra o padrão a copiar:
  `<Link href="/dashboard">`.
- **Padrão de página secundária** já estabelecido em
  [next-frontend/app/dashboard/page.tsx](../next-frontend/app/dashboard/page.tsx): gate de auth
  (`authReady`/`user`), header com link de volta, chama `lib/api.ts`. A página de prompts deve
  seguir o mesmo esqueleto.
- **Permissão**: `AppUser` (`next-frontend/lib/auth.ts:3-12`) já carrega `is_staff`/
  `is_superuser` vindos do JWT (`backend/workflow/auth_views.py:109-111`). Não precisa de
  sistema de papéis novo — usar `is_staff` como "pode editar prompt".
- **Padrão de versionamento/auditoria já provado em produção**: `save_human_corrected_artifact`
  em `backend/workflow/runner.py` já faz exatamente o que uma edição de prompt precisa —
  gravar uma nova versão, manter histórico, permitir reverter. O endpoint
  `GET /workflow/gold-set.jsonl` já exporta esse histórico com diffs campo a campo
  (`review.get("field_diffs")`). O modelo de prompt deve seguir esse mesmo desenho, só que como
  entidade global (não por `run_id`).
- **Django admin já está instalado** (`admin.site.urls` em `backend/core/urls.py:11`) — dá pra
  ter uma interface de edição funcional no dia 1, antes mesmo da página Next.js existir.

## O catálogo real de prompts editáveis hoje

Só 5 prompts realmente influenciam uma chamada de LLM em produção (os outros, como o
`NORMALIZE_PROMPT` do `pipe/agent/` e do `pipe/document_preparation/agent/prompts.py`, são
mortos/não usados por nenhum serviço ativo — não entram no catálogo):

| Chave proposta | Serviço | Função que consome | Placeholder obrigatório | Frágil hoje? |
|---|---|---|---|---|
| `document_preparation.segmentar_em_blocos` | `document_preparation` | `segmentar_em_blocos_ia` (`agent/tools.py`) | nenhum (vai como `SystemMessage`, dado entra por `HumanMessage` separado) | Não |
| `document_preparation.anon_chat_phi` | `document_preparation` | `anon_chat_phi` (`agent/tools.py`) | `{text}` (`str.format`) | **Sim** — se `{text}` for removido, `.format()` não erra, só devolve o prompt sem o texto clínico, silenciosamente |
| `ai_extraction.categorize` | `ai_extraction` | `infer_clinical_category` (`agent/tools.py`) | `{text}` (LangChain `ChatPromptTemplate`) | Sim, mesmo risco |
| `ai_extraction.normalize` | `ai_extraction` | `expand_medical_terms` → `_normalize_prompt()` | `{text}` | Parcialmente mitigado — já tem fallback quando falta `{text}`, mas o fallback é a causa do vazamento "Texto resultante:" já documentado (ver Fase 0) |
| `ai_extraction.intl_clinical_terms` | `ai_extraction` | `intl_clinical_terms` (`agent/tools.py`) | `{text}` e `{max_terms}` | **Sim, pior** — se um placeholder inesperado for digitado por engano, `.format()` levanta `KeyError` e quebra a chamada |

Essa tabela é o contrato que a validação de salvamento (Fase 3) precisa impor por chave.

## Arquitetura de entrega — por que injetar via orquestrador, não via DB direto nos serviços

Os nove microsserviços rodam como deployments Cloud Run independentes, cada um só com
`OPENAI_API_KEY`/env vars — nenhum tem credencial de Postgres hoje. Duas opções:

1. Cada serviço consulta o Postgres do Django diretamente a cada chamada (cache + TTL).
2. **O Django, que já é o único orquestrador** (`backend/workflow/runner.py:call_service`,
   que já faz `POST` pra cada estágio), passa o prompt ativo dentro do próprio payload que já
   envia.

A opção 2 não exige nenhuma credencial nova, nenhuma regra de rede nova, e não muda nada para
quem chama um serviço diretamente (debug, teste) — sem o campo `prompt_overrides` no payload,
o serviço cai no `default_content` embutido no código, exatamente o comportamento de hoje.
**Usar a opção 2.**

## Modelo de dados (`backend/workflow/models.py`)

```python
class PromptTemplate(models.Model):
    key = models.SlugField(unique=True)          # "ai_extraction.normalize"
    service = models.CharField(max_length=64)     # "ai_extraction"
    label = models.CharField(max_length=160)       # "Normalização de siglas"
    description = models.TextField(blank=True)
    required_placeholders = models.JSONField(default=list)  # ["{text}"]
    default_content = models.TextField()           # seed = constante Python atual
    active_version = models.ForeignKey(
        "PromptVersion", null=True, on_delete=models.SET_NULL, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)


class PromptVersion(models.Model):
    prompt = models.ForeignKey(PromptTemplate, related_name="versions", on_delete=models.CASCADE)
    content = models.TextField()
    created_by = models.CharField(max_length=160)   # user.email
    created_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=240, blank=True)
    is_valid = models.BooleanField(default=True)     # resultado da validação de placeholder
```

Publicar = criar `PromptVersion` novo + repontar `active_version`. Reverter = repontar
`active_version` pra uma linha antiga (sem apagar nada) — mesmo desenho de "append + repoint"
já usado por `ArtifactReference`/`PipelineStageExecution`.

## API no Django (`backend/workflow/prompt_views.py`, novo arquivo)

| Rota | Método | Auth | Faz |
|---|---|---|---|
| `/workflow/prompts/` | GET | qualquer usuário logado | lista os 5, com conteúdo ativo, `label`, `service`, `updated_at` |
| `/workflow/prompts/<key>/` | GET | qualquer usuário logado | um prompt + histórico completo de versões |
| `/workflow/prompts/<key>/` | PATCH | `is_staff` | valida placeholders obrigatórios → cria `PromptVersion` → publica |
| `/workflow/prompts/<key>/rollback/` | POST | `is_staff` | repontar `active_version` pra uma versão anterior |
| `/workflow/prompts/<key>/preview/` | POST | `is_staff` | roteia pro serviço dono via `call_service` (mesmo mecanismo de `PIPE_SERVICE_<NAME>_URL` que já existe), devolve saída crua do LLM, **sem gravar nada** |

Seguir o mesmo estilo de `backend/workflow/views.py` (função + `JsonResponse` + `_cors`, sem
DRF — o projeto não usa DRF).

## Entrega ao pipeline (`backend/workflow/runner.py`)

Antes de cada `call_service(stage.service, stage.path, payload)`, montar:

```python
overrides = {
    p.key: p.active_version.content
    for p in PromptTemplate.objects.filter(service=stage.service).select_related("active_version")
    if p.active_version
}
payload["prompt_overrides"] = overrides
```

Nos serviços, cada `@tool` que hoje usa a constante direto (`ANON_CHAT_PHI_PROMPT_TEMPLATE`,
`SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE`, `CATEGORIZE_PROMPT_TEMPLATE`, `NORMALIZE_PROMPT`,
`INTL_CLINICAL_TERMS_PROMPT_TEMPLATE`) passa a aceitar um parâmetro opcional
`prompt_override: str | None = None`, usando `prompt_override or DEFAULT_CONSTANT`. Chamada
direta ao serviço sem esse campo no payload = comportamento idêntico ao de hoje.

## Endpoint de preview nos microsserviços

`POST /prompts/preview` em `document_preparation` e `ai_extraction`: recebe
`{prompt_key, content, sample_input}`, roda só a chamada de LLM correspondente (sem gravar
artefato/estado), devolve a saída bruta. É o que dá ao médico a resposta real "onde estão as
respostas" — ele edita, testa contra um texto de exemplo, vê a saída, só depois publica.

## Frontend (`next-frontend`)

- `lib/types.ts` — adicionar `PromptTemplate`, `PromptVersion`.
- `lib/prompts.ts` (novo, mesmo padrão de `lib/api.ts`): `listPrompts()`, `fetchPrompt(key)`,
  `updatePrompt(key, content, note)`, `rollbackPrompt(key, versionId)`,
  `previewPrompt(key, content, sampleText)`.
- `app/prompts/page.tsx` (novo, mesmo esqueleto de `app/dashboard/page.tsx`): lista os 5
  prompts agrupados por serviço; ao selecionar um, abre editor com:
  - textarea do conteúdo ativo;
  - checklist ao vivo dos placeholders obrigatórios (usa `required_placeholders` do backend);
  - painel "testar com exemplo" (textarea de texto clínico + botão → chama `/preview`);
  - histórico de versões (autor, data, nota, botão "reverter" por linha);
  - "Salvar e publicar", desabilitado até a checklist de placeholder passar.
  - se `!user.is_staff`: mostrar tudo em modo leitura, sem os botões de escrita.
- `app/page.tsx:720-723` — trocar o `<button>` morto por
  `<Link className="chat-nav-item" href="/prompts">`, igual ao padrão do botão Dashboard.

## Salvaguardas

1. **Validação de placeholder obrigatório no PATCH** (tabela acima) — rejeita a publicação
   antes de qualquer serviço rodar com um prompt quebrado.
2. **Preview obrigatório antes de publicar** — decisão de produto, não técnica: a UI pode exigir
   que "Testar com exemplo" tenha rodado pelo menos uma vez na sessão de edição atual antes de
   habilitar "Publicar".
3. **Reversão instantânea** — como toda versão fica guardada, reverter é só repontar
   `active_version`, sem redeploy.
4. **Auditoria automática** — `PromptVersion` já é o log completo (quem, quando, o quê); nenhum
   trabalho extra além do modelo em si.
5. **Django admin como via de emergência** — registrar os dois modelos em
   `backend/workflow/admin.py` dá um editor funcional para superusuário mesmo se a página
   Next.js cair.

## Fases de implementação

**Fase 0 — Endurecer os dois prompts frágeis antes de expor edição (pequeno, sem UI)**
- `ai_extraction/agent/tools.py:_normalize_prompt` — parar de fazer fallback silencioso quando
  falta `{text}` (é a causa direta do vazamento `"Texto resultante:"` já documentado nesta
  sessão); preencher o próprio `NORMALIZE_PROMPT` com um texto de verdade (hoje termina em
  `"..."`) — essa correção vira o primeiro item real do histórico de versão.
- `intl_clinical_terms`: capturar `KeyError` de `.format()` e devolver erro claro em vez de
  quebrar a chamada.

**Fase 1 — Modelo de dados + seed**
- `PromptTemplate`/`PromptVersion` em `backend/workflow/models.py` + migração.
- Management command `seed_prompts` que lê as 5 constantes `.py` atuais e cria os registros —
  garante que o banco começa idêntico ao que roda hoje, zero mudança de comportamento.
- Registrar os dois modelos em `backend/workflow/admin.py`.

**Fase 2 — Entrega ao pipeline**
- `runner.py` monta `prompt_overrides` por estágio antes de `call_service`.
- `document_preparation/agent/tools.py` e `ai_extraction/agent/tools.py` aceitam o override
  opcional em cada `@tool`.

**Fase 3 — API administrativa no Django**
- `prompt_views.py` com as 5 rotas da tabela acima + validação de placeholder + gate `is_staff`.

**Fase 4 — Endpoint de preview nos microsserviços**
- `POST /prompts/preview` em `document_preparation` e `ai_extraction`.

**Fase 5 — Página no Next.js**
- `lib/prompts.ts`, `app/prompts/page.tsx`, ligar o botão da sidebar.

**Fase 6 — Documentação**
- Atualizar a seção "Variáveis de ambiente" dos READMEs de `document_preparation` e
  `ai_extraction` (já escritos nesta sessão) com uma nota "prompt de `<chave>` agora vem do
  banco via `/prompts`, este arquivo é só o valor padrão de fallback".

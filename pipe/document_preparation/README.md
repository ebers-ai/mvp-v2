# document_preparation

Segmenta o texto bruto em blocos por título, redige PHI e fatia o resultado em chunks
processáveis pelo resto do pipeline (ver [pipe/README.md](../README.md)).

## Endpoint

`POST /prepare`

## Entrada

Artefato `IngestionResult` (via `input_artifacts`). Usa `raw_document.text` e
`raw_document.text_sha256`.

## Saída

Schema `DocumentPreparationResult` → `result.v1.json`.

| Campo | Conteúdo |
|---|---|
| `prepared_document.blocos` | blocos detectados, cada um com `titulo_detectado` e `linhas` |
| `anonymized_document.text` / `.phi_map` | texto anonimizado e o mapa de substituições |
| `chunks[]` | `id`, `paragrafo` (título do bloco de origem), `raw`, `anon`, mais campos vazios que as etapas seguintes preenchem (`normalized`, `clinical_category`, `concepts_text`, `assertion_detection`, `primary_snomed`...) |

O schema permite um campo `confidence` (0–1), mas o serviço não calcula nenhum valor real hoje
— o campo é simplesmente omitido da resposta em vez de simular uma medida (ver limitações).

`chunks[].raw` **já é texto pós-anonimização** (ver limitações) — não confundir com o texto
realmente bruto, que só existe em `IngestionResult`.

## O que acontece internamente

Grafo LangGraph de 4 nós em `pipe/document_preparation/agent/graph.py`:

1. **`preprocess`** — `ler_e_segmentar` quebra o texto em linhas; `segmentar_em_blocos_ia`
   (LLM, prompt `SEGMENTAR_EM_BLOCOS_IA_PROMPT_TEMPLATE`) agrupa as linhas em blocos por
   título. Sem `OPENAI_API_KEY` ou se a chamada falhar, cai no fallback heurístico
   `_fallback_split_blocks`, que reconhece só os títulos fixos em `_KNOWN_SECTION_TITLES`.
2. **`anonymize`** — para cada bloco, `anon_chat_phi` (LLM, prompt
   `ANON_CHAT_PHI_PROMPT_TEMPLATE`) substitui PHI por tags `<PHI_000N>` e devolve um `phi_map`
   local. Os mapas de todos os blocos são mesclados num `global_phi_map` único via
   `dict.update()`.
3. **`segment`** — `clean_anon` remove as tags `<PHI_000N>` do texto por regex, sem reinserir
   nenhum valor. O texto limpo passa por `RecursiveCharacterTextSplitter` (`chunk_size=150`) e,
   se `USE_SEMANTIC_CHUNKER=true` e houver `OPENAI_API_KEY`, por um `SemanticChunker`
   (embeddings) em seguida. O join entre fragmentos usa espaço simples — quebras de linha
   originais entre subcampos (ex.: `AC:`/`AP:`) não sobrevivem a este estágio.
4. **`persist_result`** — só atualiza o status.

## Variáveis de ambiente

| Var | Uso | Default |
|---|---|---|
| `OPENAI_API_KEY` | habilita segmentação e anonimização por LLM; sem ela, usa os fallbacks heurísticos | — |
| `ANON_MODEL` / `MODEL` | modelo usado nas chamadas de LLM desta etapa | `gpt-4o-mini` |
| `USE_SEMANTIC_CHUNKER` | liga o `SemanticChunker` sobre o texto já fatiado | `true` |

## Rodar localmente

```bash
uvicorn pipe.document_preparation.server.webapp:app --host 0.0.0.0 --port 8080
```

## Limitações conhecidas

Verificadas em execução real durante auditoria desta pipeline (não são hipóteses):

- **Colisão de PHI**: a numeração de `<PHI_000N>` reinicia a cada chamada de LLM por bloco;
  como o merge é um `dict.update()` simples, chaves iguais vindas de blocos diferentes se
  sobrescrevem silenciosamente. A mesma sigla administrativa (`MEI`) já foi redigida como se
  fosse nome de pessoa em dois documentos de teste distintos.
- **Sem lista de exclusão clínica**: `ANON_CHAT_PHI_PROMPT_TEMPLATE` não distingue nome próprio
  de nome de remédio/organismo/sigla de seção — qualquer termo incomum é candidato a virar PHI
  e ser apagado sem deixar rastro.
- **`raw` não é bruto**: `chunks[].raw` é preenchido com o mesmo valor de `chunks[].anon`
  (pós-anonimização). Não existe, em nenhum artefato persistido desta etapa em diante, o texto
  anterior à anonimização.

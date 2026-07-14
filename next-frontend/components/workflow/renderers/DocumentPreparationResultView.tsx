import { asArray, asObject, textValue, type JsonObject } from "../../../lib/workflow";

const textFromChunks = (chunks: unknown[]) =>
  chunks
    .map((chunk) => {
      const row = asObject(chunk);
      return textValue(row.anon || row.text || row.content);
    })
    .filter(Boolean)
    .join("\n\n");

type PhiEntry = {
  token: string;
  marker: string;
  value: string;
  count: number;
};

type TextPart = { type: "text"; text: string } | { type: "phi"; text: string; entry: PhiEntry };

const escapeRegex = (value: string) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

const markerForToken = (token: string) => (token.startsWith("<") && token.endsWith(">") ? token : `<${token}>`);

const countTokenOccurrences = (text: string, token: string) => {
  const marker = markerForToken(token);
  const markerMatches = text.match(new RegExp(escapeRegex(marker), "g")) || [];
  const bareMatches = marker === token ? [] : text.match(new RegExp(`(?<!<)${escapeRegex(token)}(?!>)`, "g")) || [];
  return markerMatches.length + bareMatches.length;
};

const phiEntriesFromMap = (phiMap: JsonObject, text: string): PhiEntry[] =>
  Object.entries(phiMap)
    .map(([token, value]) => ({
      token,
      marker: markerForToken(token),
      value: textValue(value),
      count: countTokenOccurrences(text, token)
    }))
    .sort((left, right) => left.token.localeCompare(right.token));

const annotateText = (text: string, entries: PhiEntry[]): TextPart[] => {
  if (!text || !entries.length) return text ? [{ type: "text", text }] : [];

  const variants = entries
    .flatMap((entry) => [
      { key: entry.marker, entry },
      { key: entry.token, entry }
    ])
    .sort((left, right) => right.key.length - left.key.length);
  const byVariant = new Map(variants.map((item) => [item.key, item.entry]));
  const pattern = new RegExp(`(${variants.map((item) => escapeRegex(item.key)).join("|")})`, "g");

  return text
    .split(pattern)
    .filter(Boolean)
    .map((part) => {
      const entry = byVariant.get(part);
      return entry ? { type: "phi", text: part, entry } : { type: "text", text: part };
    });
};

type DocumentBlock = { titulo_detectado: string; linhas: string[] };

const blocksFromPrepared = (prepared: JsonObject): DocumentBlock[] =>
  asArray(prepared.blocos).map((item) => {
    const row = asObject(item);
    return {
      titulo_detectado: textValue(row.titulo_detectado) || "Sem título",
      linhas: asArray(row.linhas).map(textValue)
    };
  });

export function DocumentPreparationResultView({ payload, sourcePayload }: { payload: JsonObject; sourcePayload?: JsonObject }) {
  const sourceRaw = asObject(sourcePayload?.raw_document);
  const anonymized = asObject(payload.anonymized_document);
  const prepared = asObject(payload.prepared_document);
  const chunks = asArray(payload.chunks);
  const blocks = blocksFromPrepared(prepared);
  const phiMap = asObject(anonymized.phi_map);
  const rawText = textValue(sourceRaw.text);
  const anonymizedText = textValue(anonymized.text);
  const preparedText = textValue(prepared.text) || textFromChunks(chunks) || anonymizedText;
  const displayText = anonymizedText || rawText || preparedText;
  const phiEntries = phiEntriesFromMap(phiMap, displayText);
  const annotatedText = annotateText(displayText, phiEntries);
  const phiOccurrences = phiEntries.reduce((total, entry) => total + entry.count, 0);

  return (
    <div className="text-transform-view">
      <div className="text-stage-header">
        <span className="mono-label">Análise document_preparation</span>
        <strong>Texto completo com anonimizações</strong>
      </div>

      <div className="document-preparation-field">
        <div className="document-preparation-metrics">
          <div>
            <span className="mono-label">Texto bruto</span>
            <strong>{rawText.length || "-"}</strong>
          </div>
          <div>
            <span className="mono-label">Texto analisado</span>
            <strong>{displayText.length || "-"}</strong>
          </div>
          <div>
            <span className="mono-label">Anonimizações</span>
            <strong>{phiOccurrences || 0}</strong>
          </div>
          <div>
            <span className="mono-label">Fragmentos</span>
            <strong>{chunks.length}</strong>
          </div>
        </div>

        <div className="document-preparation-text" aria-label="Texto completo anonimizado">
          {annotatedText.length ? (
            annotatedText.map((part, index) =>
              part.type === "phi" ? (
                <mark className="phi-token" key={`${part.entry.token}-${index}`} title={`${part.entry.marker}: ${part.entry.value}`}>
                  {part.text}
                </mark>
              ) : (
                <span key={`text-${index}`}>{part.text}</span>
              )
            )
          ) : (
            <span>Sem texto preparado neste artefato.</span>
          )}
        </div>

        <div className="document-blocks-panel">
          <div className="mono-label">Texto segmentado em blocos</div>
          {blocks.length ? (
            <div className="document-blocks-list">
              {blocks.map((block, index) => (
                <div className="document-block-row" key={`${block.titulo_detectado}-${index}`}>
                  <div className="document-block-title">{block.titulo_detectado}</div>
                  <pre className="document-block-text">{block.linhas.join("\n") || "Sem linhas neste bloco."}</pre>
                </div>
              ))}
            </div>
          ) : (
            <div className="phi-empty">Nenhum bloco reportado pelo document_preparation.</div>
          )}
        </div>

        <div className="phi-map-panel">
          <div className="mono-label">O que foi anonimizado</div>
          {phiEntries.length ? (
            <div className="phi-map-list">
              {phiEntries.map((entry) => (
                <div className="phi-map-row" key={entry.token}>
                  <code>{entry.marker}</code>
                  <strong>{entry.value || "valor removido"}</strong>
                  <span>{entry.count} ocorrência{entry.count === 1 ? "" : "s"}</span>
                </div>
              ))}
            </div>
          ) : (
            <div className="phi-empty">Nenhuma anonimização reportada pelo phi_map.</div>
          )}
        </div>
      </div>
    </div>
  );
}

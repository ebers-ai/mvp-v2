import type { ArtifactReference } from "../../lib/types";
import { asObject, schemaLabels, textValue, type JsonObject } from "../../lib/workflow";

const payloadDetails = (payload?: JsonObject): Array<[string, string]> => {
  if (!payload) return [];
  const prepared = asObject(payload.prepared_document);
  const raw = asObject(payload.raw_document);
  const summary = asObject(payload.summary);
  const details: Array<[string, string]> = [];
  if (prepared.block_count !== undefined) details.push(["block_count", textValue(prepared.block_count)]);
  if (summary.chars !== undefined) details.push(["chars", textValue(summary.chars)]);
  if (summary.lines !== undefined) details.push(["lines", textValue(summary.lines)]);
  if (raw.received_at) details.push(["received_at", textValue(raw.received_at)]);
  return details;
};

export function ArtifactTechnicalDetails({ artifact, payload }: { artifact: ArtifactReference; payload?: JsonObject }) {
  const details = payloadDetails(payload);
  return (
    <details className="technical-details">
      <summary>Detalhes técnicos</summary>
      <dl>
        {details.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
        <div>
          <dt>tipo</dt>
          <dd>{schemaLabels[artifact.schema_name] || "Artefato clínico"}</dd>
        </div>
        <div>
          <dt>created</dt>
          <dd>{artifact.created_at}</dd>
        </div>
      </dl>
    </details>
  );
}

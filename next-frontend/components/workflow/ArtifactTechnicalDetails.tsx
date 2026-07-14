import type { ArtifactReference } from "../../lib/types";
import { asObject, shortId, textValue, type JsonObject } from "../../lib/workflow";

const payloadDetails = (payload?: JsonObject): Array<[string, string]> => {
  if (!payload) return [];
  const prepared = asObject(payload.prepared_document);
  const raw = asObject(payload.raw_document);
  const summary = asObject(payload.summary);
  const details: Array<[string, string]> = [];
  if (prepared.block_count !== undefined) details.push(["block_count", textValue(prepared.block_count)]);
  if (prepared.source_text_sha256) details.push(["source_text_sha256", textValue(prepared.source_text_sha256)]);
  if (raw.text_sha256) details.push(["text_sha256", textValue(raw.text_sha256)]);
  if (summary.chars !== undefined) details.push(["chars", textValue(summary.chars)]);
  if (summary.lines !== undefined) details.push(["lines", textValue(summary.lines)]);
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
          <dt>schema</dt>
          <dd>{artifact.schema_name}</dd>
        </div>
        <div>
          <dt>sha256</dt>
          <dd title={artifact.sha256}>{shortId(artifact.sha256, 12, 8)}</dd>
        </div>
        <div>
          <dt>uri</dt>
          <dd>{artifact.uri}</dd>
        </div>
        <div>
          <dt>run</dt>
          <dd>{artifact.run_id}</dd>
        </div>
        <div>
          <dt>document</dt>
          <dd>{artifact.document_id}</dd>
        </div>
        <div>
          <dt>created</dt>
          <dd>{artifact.created_at}</dd>
        </div>
      </dl>
    </details>
  );
}

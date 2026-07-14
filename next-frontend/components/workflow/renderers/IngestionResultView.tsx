import { asObject, textValue, type JsonObject } from "../../../lib/workflow";

export function IngestionResultView({ payload }: { payload: JsonObject }) {
  const rawDocument = asObject(payload.raw_document);
  const text = textValue(rawDocument.text);

  return (
    <div className="text-transform-view">
      <div className="text-stage-header">
        <span className="mono-label">Texto bruto</span>
        <strong>Entrada clínica recebida</strong>
      </div>
      <pre className="clinical-text-block">{text || "Sem texto clínico no artefato."}</pre>
    </div>
  );
}


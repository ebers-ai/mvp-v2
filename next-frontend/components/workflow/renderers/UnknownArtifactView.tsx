import { type JsonObject } from "../../../lib/workflow";
import { PrimitiveSummary } from "./RendererPrimitives";

export function UnknownArtifactView({ schemaName, payload }: { schemaName: string; payload: JsonObject }) {
  return (
    <div className="unknown-artifact">
      <strong>{schemaName}</strong>
      <p>Não existe renderer específico para este schema. Os campos primitivos aparecem abaixo; o JSON completo está em “Editar JSON bruto”.</p>
      <PrimitiveSummary payload={payload} />
    </div>
  );
}


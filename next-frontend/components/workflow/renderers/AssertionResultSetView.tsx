import { asArray, asObject, textValue, type JsonObject } from "../../../lib/workflow";
import { Badge } from "../StatusBadge";
import { EmptyRendererState } from "./RendererPrimitives";

export function AssertionResultSetView({ payload }: { payload: JsonObject }) {
  const assertions = asArray(payload.assertions).map(asObject);
  if (!assertions.length) return <EmptyRendererState />;

  return (
    <div className="structured-list">
      {assertions.map((assertion, index) => {
        const span = asObject(assertion.source_span);
        const status = textValue(assertion.assertion_status || "possible");
        const entity = textValue(assertion.source_concept || assertion.normalized_text || assertion.entity_id || `Entidade ${index + 1}`);
        return (
          <div className="structured-row" key={`${entity}-${index}`}>
            <div>
              <strong>{entity}</strong>
              <span>{textValue(span.text) || "Sem evidência textual"}</span>
            </div>
            <Badge status={status === "present" ? "completed" : status === "absent" ? "blocked" : "review_required"}>{status}</Badge>
          </div>
        );
      })}
    </div>
  );
}


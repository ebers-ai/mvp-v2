import { textValue, type JsonObject } from "../../../lib/workflow";
import { Badge } from "../StatusBadge";
import { EmptyRendererState, rowsFrom } from "./RendererPrimitives";

export function ReconciliationResultView({ payload }: { payload: JsonObject }) {
  const decisions = rowsFrom(payload, "decisions");
  if (!decisions.length) return <EmptyRendererState />;

  return (
    <div className="structured-list">
      {decisions.map((decision, index) => {
        const value = textValue(decision.decision || decision.status || "pendente");
        return (
          <div className="structured-row" key={`${textValue(decision.entity_id)}-${index}`}>
            <div>
              <strong>{value}</strong>
              <span>{textValue(decision.reason) || textValue(decision.entity_id)}</span>
            </div>
            <Badge status={value === "revisaoHumana" ? "review_required" : "completed"} />
          </div>
        );
      })}
    </div>
  );
}


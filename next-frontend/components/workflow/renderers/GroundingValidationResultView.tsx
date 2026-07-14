import { textValue, type JsonObject } from "../../../lib/workflow";
import { Badge } from "../StatusBadge";
import { EmptyRendererState, rowsFrom } from "./RendererPrimitives";

export function GroundingValidationResultView({ payload }: { payload: JsonObject }) {
  const checks = rowsFrom(payload, "grounding_checks", "checks", "results");
  if (!checks.length) return <EmptyRendererState />;

  return (
    <div className="structured-list">
      {checks.map((check, index) => {
        const passed = check.passed === true || check.result === "pass" || check.status === "passed";
        const label = textValue(check.name || check.check || check.entity_id || `Check ${index + 1}`);
        return (
          <div className="structured-row" key={`${label}-${index}`}>
            <div>
              <strong>{label}</strong>
              <span>{textValue(check.message || check.reason || check.source_span)}</span>
            </div>
            <Badge status={passed ? "completed" : "failed"}>{passed ? "pass" : "fail"}</Badge>
          </div>
        );
      })}
    </div>
  );
}


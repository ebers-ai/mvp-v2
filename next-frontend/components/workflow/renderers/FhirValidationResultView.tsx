import { textValue, type JsonObject } from "../../../lib/workflow";
import { Badge } from "../StatusBadge";
import { EmptyRendererState, rowsFrom } from "./RendererPrimitives";

export function FhirValidationResultView({ payload }: { payload: JsonObject }) {
  const issues = rowsFrom(payload, "validation_results", "issues", "results");
  if (!issues.length) return <EmptyRendererState text="Sem issues FHIR reportados." />;

  return (
    <div className="structured-list">
      {issues.map((issue, index) => {
        const severity = textValue(issue.severity || issue.level || issue.status || "info");
        const failed = ["error", "fatal", "failed"].includes(severity);
        return (
          <div className="structured-row" key={`${severity}-${index}`}>
            <div>
              <strong>{severity}</strong>
              <span>{textValue(issue.message || issue.diagnostics || issue.detail || issue.path)}</span>
            </div>
            <Badge status={failed ? "failed" : severity === "warning" ? "review_required" : "completed"} />
          </div>
        );
      })}
    </div>
  );
}


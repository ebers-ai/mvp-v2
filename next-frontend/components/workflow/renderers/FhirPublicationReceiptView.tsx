import { textValue, type JsonObject } from "../../../lib/workflow";
import { Badge } from "../StatusBadge";
import { EmptyRendererState, rowsFrom } from "./RendererPrimitives";

export function FhirPublicationReceiptView({ payload }: { payload: JsonObject }) {
  const receipts = rowsFrom(payload, "receipts", "publication_receipts", "outcomes");
  if (!receipts.length) return <EmptyRendererState text="Sem publicação confirmada neste artefato." />;

  return (
    <div className="structured-list">
      {receipts.map((receipt, index) => {
        const outcome = textValue(receipt.outcome || receipt.status || "unknown");
        const failed = ["failed", "error", "blocked"].includes(outcome);
        return (
          <div className="structured-row" key={`${outcome}-${index}`}>
            <div>
              <strong>{textValue(receipt.resource_type || receipt.resourceType || receipt.type || "Resource")}</strong>
              <span>{textValue(receipt.id || receipt.resource_id || receipt.location || outcome)}</span>
            </div>
            <Badge status={failed ? "failed" : "completed"}>{outcome}</Badge>
          </div>
        );
      })}
    </div>
  );
}


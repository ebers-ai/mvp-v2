import { asObject, textValue, type JsonObject } from "../../../lib/workflow";
import { Badge } from "../StatusBadge";
import { EmptyRendererState, rowsFrom } from "./RendererPrimitives";

export function FhirTransactionCandidateView({ payload }: { payload: JsonObject }) {
  const bundle = asObject(payload.bundle_candidate);
  const entries = rowsFrom(bundle, "entry");
  const blocked = rowsFrom(bundle, "blocked_entities");

  if (!entries.length && !blocked.length) return <EmptyRendererState text="Sem recursos FHIR gerados." />;

  return (
    <div className="structured-stack">
      {entries.length ? (
        <div className="structured-list">
          {entries.map((entry, index) => {
            const resource = asObject(entry.resource);
            return (
              <div className="structured-row" key={`${textValue(entry.fullUrl)}-${index}`}>
                <div>
                  <strong>{textValue(resource.resourceType || "Resource")}</strong>
                  <span>{textValue(resource.id || entry.fullUrl)}</span>
                </div>
                <Badge status="completed">gerado</Badge>
              </div>
            );
          })}
        </div>
      ) : null}
      {blocked.length ? (
        <div className="structured-list">
          {blocked.map((item, index) => (
            <div className="structured-row" key={`${textValue(item.entity_id)}-${index}`}>
              <div>
                <strong>{textValue(item.entity_id || `Bloqueio ${index + 1}`)}</strong>
                <span>{textValue(item.reason)}</span>
              </div>
              <Badge status="review_required">bloqueado</Badge>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}


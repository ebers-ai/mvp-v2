"use client";

import { asArray, asObject, textValue, type JsonObject } from "../../../lib/workflow";
import { EmptyRendererState } from "./RendererPrimitives";

export function TerminologyMappingResultView({
  payload,
  onPayloadChange
}: {
  payload: JsonObject;
  onPayloadChange: (payload: JsonObject) => void;
}) {
  const mappings = asArray(payload.terminology_mappings).map(asObject);

  const updateMapping = (index: number, patch: JsonObject) => {
    const nextMappings = mappings.map((mapping, current) => (current === index ? { ...mapping, ...patch } : mapping));
    const hasReview = nextMappings.some((mapping) => Boolean(mapping.requires_human_review));
    onPayloadChange({
      ...payload,
      status: hasReview ? "review_required" : "completed",
      terminology_mappings: nextMappings
    });
  };

  const updateSnomed = (index: number, field: "code" | "display", value: string) => {
    const mapping = mappings[index] || {};
    const selected = asObject(mapping.selected_snomed);
    const code = field === "code" ? value.trim() : textValue(selected.code).trim();
    const display = field === "display" ? value : textValue(selected.display || mapping.source_concept);
    const hasCode = Boolean(code);
    updateMapping(index, {
      selected_snomed: hasCode ? { code, display: display || textValue(mapping.source_concept), match_type: "human" } : null,
      requires_human_review: !hasCode,
      review_reason: hasCode ? "" : textValue(mapping.review_reason || "missing_snomed_candidate")
    });
  };

  if (!mappings.length) return <EmptyRendererState text="Sem mapeamentos SNOMED neste artefato." />;

  return (
    <div className="mapping-list">
      {mappings.map((mapping, index) => {
        const span = asObject(mapping.source_span);
        const selected = asObject(mapping.selected_snomed);
        return (
          <div className="mapping-row" key={`${textValue(mapping.entity_id)}-${index}`}>
            <div className="mapping-main">
              <div className="mapping-title">{textValue(mapping.source_concept) || textValue(mapping.entity_id)}</div>
              <div className="stage-meta">{textValue(span.text) || "sem span"} · {textValue(mapping.review_reason) || "sem pendência"}</div>
            </div>
            <label>
              Status
              <select value={textValue(mapping.assertion_status || "present")} onChange={(event) => updateMapping(index, { assertion_status: event.target.value })}>
                <option value="present">present</option>
                <option value="absent">absent</option>
                <option value="possible">possible</option>
              </select>
            </label>
            <label>
              SNOMED code
              <input value={textValue(selected.code)} onChange={(event) => updateSnomed(index, "code", event.target.value)} placeholder="ex: 21522001" />
            </label>
            <label>
              Display
              <input value={textValue(selected.display || mapping.source_concept)} onChange={(event) => updateSnomed(index, "display", event.target.value)} />
            </label>
            <label className="checkbox-line">
              <input
                checked={!Boolean(mapping.requires_human_review)}
                type="checkbox"
                onChange={(event) =>
                  updateMapping(index, {
                    requires_human_review: !event.target.checked,
                    review_reason: event.target.checked ? "" : textValue(mapping.review_reason || "human_review_requested")
                  })
                }
              />
              Revisado
            </label>
          </div>
        );
      })}
    </div>
  );
}


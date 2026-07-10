import { useState } from "react";
import { ClinicalChunk, ClinicalEntity } from "@/types/clinical";
import StatusIndicator from "./StatusIndicator";
import { ChevronRight } from "lucide-react";

interface ChunkCardProps {
  chunk: ClinicalChunk;
}

type Section = "RAW" | "ANON" | "NORMALIZED" | "CATEGORY" | "CONCEPTS" | "ASSERTION" | "SNOMED" | "FHIR";

const SECTIONS: Section[] = ["RAW", "ANON", "NORMALIZED", "CATEGORY", "CONCEPTS", "ASSERTION", "SNOMED", "FHIR"];
const SECTION_LABELS: Record<Section, string> = {
  RAW: "Bruto",
  ANON: "Anonimizado",
  NORMALIZED: "Normalizado",
  CATEGORY: "Categoria",
  CONCEPTS: "Conceitos",
  ASSERTION: "Assertion",
  SNOMED: "SNOMED",
  FHIR: "FHIR",
};

const asPercent = (value: unknown) => {
  if (typeof value !== "number" || !Number.isFinite(value)) return "--";
  return `${Math.round(value * 100)}%`;
};

const EntitySummary = ({ entity }: { entity: ClinicalEntity }) => {
  const fhirDisabled = entity.fhir_mapping?.disabled === true && entity.fhir_mapping?.resource_type == null;
  return (
    <div className="rounded-md border border-border bg-background px-3 py-2">
      <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <div className="truncate text-sm font-medium text-foreground">
            {entity.surface_span || entity.original_text || "(sem texto)"}
          </div>
          <div className="mt-1 truncate text-xs text-muted-foreground">
            {entity.normalized_entity || entity.normalized_text || entity.source_concept || "--"}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap gap-1">
          <span className="rounded bg-secondary px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
            {entity.assertion_status || "unknown"}
          </span>
          <span className="rounded bg-secondary px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
            {entity.semantic_type || "semantic_type"}
          </span>
          <span className="rounded bg-secondary px-2 py-0.5 font-mono text-[10px] text-muted-foreground">
            {entity.semantic_role || "semantic_role"}
          </span>
        </div>
      </div>
      <div className="mt-2 grid gap-2 text-[11px] font-mono text-muted-foreground md:grid-cols-4">
        <span>cue: {entity.cue_text || "--"}</span>
        <span>conf: {asPercent(entity.context_confidence)}</span>
        <span>deriv: {entity.derivation_type || "--"}</span>
        <span>FHIR: {fhirDisabled ? "disabled" : entity.fhir_mapping?.resource_type || "--"}</span>
      </div>
      {entity.blocking_reason || entity.review_reason ? (
        <div className="mt-2 text-[11px] font-mono text-muted-foreground">
          {entity.blocking_reason || entity.review_reason}
        </div>
      ) : null}
    </div>
  );
};

const AssertionSection = ({ chunk }: { chunk: ClinicalChunk }) => {
  const entities = chunk.clinical_entities || [];
  const metrics = chunk.context_metrics?.engineering || chunk.context_metrics || {};
  return (
    <div className="space-y-3">
      <div className="grid gap-2 text-[11px] font-mono text-muted-foreground sm:grid-cols-3">
        <div className="rounded-md border border-border bg-background p-2">
          <div className="text-foreground">{entities.length}</div>
          <div>entidades</div>
        </div>
        <div className="rounded-md border border-border bg-background p-2">
          <div className="text-foreground">{String(metrics.critical_context_errors ?? 0)}</div>
          <div>erros críticos</div>
        </div>
        <div className="rounded-md border border-border bg-background p-2">
          <div className="text-foreground">{String(metrics.fhir_disabled_count ?? 0)}</div>
          <div>FHIR disabled</div>
        </div>
      </div>
      <div className="space-y-2">
        {entities.length ? (
          entities.map((entity, index) => (
            <EntitySummary key={`${entity.entity_id || entity.surface_span || "entity"}-${index}`} entity={entity} />
          ))
        ) : (
          <div className="rounded-md border border-border bg-background p-3 text-xs font-mono text-muted-foreground">
            Sem entidades contextualizadas
          </div>
        )}
      </div>
    </div>
  );
};

const ChunkCard = ({ chunk }: ChunkCardProps) => {
  const [expandedSections, setExpandedSections] = useState<Section[]>([]);

  const toggle = (section: Section) => {
    setExpandedSections((prev) =>
      prev.includes(section) ? prev.filter((item) => item !== section) : [...prev, section],
    );
  };

  const getContent = (section: Section): string => {
    switch (section) {
      case "RAW":
        return chunk.raw;
      case "ANON":
        return chunk.anon;
      case "NORMALIZED":
        return chunk.normalized;
      case "CATEGORY":
        return chunk.clinical_category;
      case "CONCEPTS":
        return chunk.concepts_text;
      case "ASSERTION":
        return JSON.stringify({
          clinical_entities: chunk.clinical_entities,
          context_metrics: chunk.context_metrics,
          context_debug: chunk.context_debug,
        }, null, 2);
      case "SNOMED":
        return JSON.stringify(chunk.primary_snomed, null, 2);
      case "FHIR":
        return JSON.stringify(chunk.fhir_structured, null, 2);
    }
  };

  const isJson = (section: Section) => section === "SNOMED" || section === "FHIR";

  return (
    <div className="border border-border rounded-lg bg-card animate-fade-in">
      <div className="flex items-center justify-between px-4 py-3 border-b border-border">
        <div className="flex items-center gap-3">
          <span className="text-xs font-mono text-muted-foreground">
            Fragmento #{chunk.id}
          </span>
          <span className="text-xs px-2 py-0.5 rounded bg-secondary text-muted-foreground font-mono">
            {chunk.clinical_category}
          </span>
        </div>
        <StatusIndicator status={chunk.status} />
      </div>

      <div className="divide-y divide-border">
        {SECTIONS.map((section) => (
          <div key={section}>
            <button
              onClick={() => toggle(section)}
              className="w-full flex items-center gap-2 px-4 py-2.5 text-xs font-mono text-muted-foreground hover:text-foreground hover:bg-accent/30 transition-colors duration-150"
            >
              <ChevronRight
                className={`h-3 w-3 transition-transform duration-200 ${
                  expandedSections.includes(section) ? "rotate-90" : ""
                }`}
              />
              {SECTION_LABELS[section]}
            </button>
            {expandedSections.includes(section) && (
              <div className="px-4 pb-3 animate-fade-in">
                {section === "ASSERTION" ? (
                  <AssertionSection chunk={chunk} />
                ) : (
                  <pre
                    className={`text-xs leading-relaxed p-3 rounded bg-secondary/50 overflow-x-auto ${
                      isJson(section)
                        ? "font-mono text-muted-foreground"
                        : "font-sans text-foreground/80 whitespace-pre-wrap"
                    }`}
                  >
                    {getContent(section)}
                  </pre>
                )}
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
};

export default ChunkCard;

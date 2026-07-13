import { useState } from "react";
import type { ReactNode } from "react";
import {
  ClinicalChunk,
  ClinicalData,
  ClinicalEntity,
  JsonRecord,
  PIPELINE_NODES,
  PipelineStage,
} from "@/types/clinical";
import StageSelector from "./StageSelector";
import DiffViewer from "./DiffViewer";
import StatusIndicator from "./StatusIndicator";
import {
  AlertTriangle,
  CheckCircle2,
  Eye,
  FileCode2,
  GitBranch,
  ListChecks,
  Shield,
  Tags,
} from "lucide-react";

interface PipelineViewProps {
  data: ClinicalData;
}

type SummaryItem = {
  label: string;
  value: string | number;
  tone?: "default" | "success" | "warning" | "error";
};

const emptyLabel = "Sem dados";

const toRecord = (value: unknown): JsonRecord => {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return value as JsonRecord;
  }
  return {};
};

const toRecordArray = (value: unknown): JsonRecord[] => {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is JsonRecord => !!item && typeof item === "object" && !Array.isArray(item));
};

const toText = (value: unknown): string => {
  if (typeof value === "string") return value;
  if (value == null) return "";
  return String(value);
};

const isUsefulValue = (value: unknown): boolean => {
  if (typeof value === "string") return value.trim().length > 0;
  if (Array.isArray(value)) return value.length > 0;
  if (value && typeof value === "object") return Object.keys(value as JsonRecord).length > 0;
  return value != null;
};

const stringify = (value: unknown): string => {
  if (!isUsefulValue(value)) return emptyLabel;
  return JSON.stringify(value, null, 2);
};

const countBy = <T,>(items: T[], getLabel: (item: T) => string): Record<string, number> => {
  return items.reduce<Record<string, number>>((acc, item) => {
    const label = getLabel(item) || "unknown";
    acc[label] = (acc[label] || 0) + 1;
    return acc;
  }, {});
};

const sortedEntries = (items: Record<string, number>): Array<[string, number]> => {
  return Object.entries(items).sort((a, b) => b[1] - a[1]);
};

const chunkTitle = (chunk: ClinicalChunk): string => {
  return chunk.paragrafo || chunk.clinical_category || `Fragmento #${chunk.id}`;
};

const getBlockLineCount = (data: ClinicalData): number => {
  return data.blocos.reduce((total, bloco) => total + bloco.linhas.length, 0);
};

const getChunkErrors = (data: ClinicalData): number => {
  return data.chunks.filter((chunk) => chunk.error).length;
};

const getAllEntities = (data: ClinicalData): ClinicalEntity[] => {
  return data.chunks.flatMap((chunk) => chunk.clinical_entities || []);
};

const getAllSnomedCodings = (data: ClinicalData): JsonRecord[] => {
  return data.chunks.flatMap((chunk) => toRecordArray(chunk.primary_snomed?.codings));
};

const getAllSnomedAudit = (data: ClinicalData): JsonRecord[] => {
  return data.chunks.flatMap((chunk) => toRecordArray(chunk.snomed_audit));
};

const getFhirResources = (data: ClinicalData): Array<{ chunk: ClinicalChunk; resource: JsonRecord }> => {
  return data.chunks
    .map((chunk) => ({ chunk, resource: toRecord(chunk.fhir_structured) }))
    .filter(({ resource }) => Object.keys(resource).length > 0);
};

const metricToneClass = (tone: SummaryItem["tone"]): string => {
  if (tone === "success") return "border-status-success/40 bg-status-success/10";
  if (tone === "warning") return "border-status-warning/40 bg-status-warning/10";
  if (tone === "error") return "border-status-error/40 bg-status-error/10";
  return "border-border bg-card";
};

const SummaryStrip = ({ items }: { items: SummaryItem[] }) => (
  <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
    {items.map((item) => (
      <div key={item.label} className={`rounded-md border p-3 ${metricToneClass(item.tone)}`}>
        <div className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">
          {item.label}
        </div>
        <div className="mt-2 text-xl font-semibold tabular-nums text-foreground">
          {item.value}
        </div>
      </div>
    ))}
  </div>
);

const NodePanel = ({
  stage,
  summary,
  children,
}: {
  stage: PipelineStage;
  summary: SummaryItem[];
  children: ReactNode;
}) => {
  const node = PIPELINE_NODES.find((item) => item.id === stage) || PIPELINE_NODES[0];
  const nodeIndex = PIPELINE_NODES.findIndex((item) => item.id === stage) + 1;

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 border-b border-border pb-4 md:flex-row md:items-end md:justify-between">
        <div>
          <div className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">
            Nodo {nodeIndex.toString().padStart(2, "0")}
          </div>
          <h3 className="mt-1 text-lg font-semibold text-foreground">{node.label}</h3>
          <div className="mt-1 font-mono text-xs text-muted-foreground">{node.id}</div>
        </div>
      </div>
      <SummaryStrip items={summary} />
      {children}
    </div>
  );
};

const EmptyState = ({ label = emptyLabel }: { label?: string }) => (
  <div className="rounded-md border border-dashed border-border p-5 text-center font-mono text-xs text-muted-foreground">
    {label}
  </div>
);

const TextBlock = ({ value, className = "" }: { value: unknown; className?: string }) => (
  <pre
    className={`max-h-[420px] overflow-auto rounded-md border border-border bg-secondary/50 p-3 font-sans text-sm leading-relaxed text-foreground/80 whitespace-pre-wrap ${className}`}
  >
    {toText(value) || emptyLabel}
  </pre>
);

const JsonBlock = ({ value }: { value: unknown }) => (
  <pre className="max-h-[420px] overflow-auto rounded-md border border-border bg-secondary/50 p-3 font-mono text-xs leading-relaxed text-muted-foreground">
    {stringify(value)}
  </pre>
);

const SectionTitle = ({
  icon,
  title,
  right,
}: {
  icon?: ReactNode;
  title: string;
  right?: ReactNode;
}) => (
  <div className="flex items-center justify-between gap-3">
    <div className="flex items-center gap-2 text-xs font-mono uppercase tracking-wider text-muted-foreground">
      {icon}
      <span>{title}</span>
    </div>
    {right}
  </div>
);

const Badge = ({
  children,
  tone = "default",
}: {
  children: ReactNode;
  tone?: "default" | "success" | "warning" | "error";
}) => (
  <span
    className={`inline-flex max-w-full items-center rounded px-2 py-0.5 font-mono text-[10px] ${
      tone === "success"
        ? "bg-status-success/15 text-status-success"
        : tone === "warning"
          ? "bg-status-warning/15 text-status-warning"
          : tone === "error"
            ? "bg-status-error/15 text-status-error"
            : "bg-secondary text-muted-foreground"
    }`}
  >
    <span className="truncate">{children}</span>
  </span>
);

const ChunkShell = ({
  chunk,
  children,
}: {
  chunk: ClinicalChunk;
  children: ReactNode;
}) => (
  <div className="rounded-md border border-border bg-card">
    <div className="flex flex-col gap-2 border-b border-border px-4 py-3 md:flex-row md:items-center md:justify-between">
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs text-muted-foreground">Fragmento #{chunk.id}</span>
          {chunk.clinical_category ? <Badge>{chunk.clinical_category}</Badge> : null}
        </div>
        <div className="mt-1 truncate text-sm font-medium text-foreground">{chunkTitle(chunk)}</div>
      </div>
      <StatusIndicator status={chunk.status || "unknown"} />
    </div>
    <div className="space-y-3 p-4">{children}</div>
  </div>
);

const BlockList = ({ data }: { data: ClinicalData }) => {
  if (!data.blocos.length) return <EmptyState />;

  return (
    <div className="space-y-2">
      {data.blocos.map((bloco, index) => (
        <div key={`${bloco.titulo_detectado}-${index}`} className="rounded-md border border-border bg-card p-4">
          <div className="mb-2 flex items-center gap-2">
            <span className="font-mono text-xs text-muted-foreground">#{index + 1}</span>
            <span className="text-sm font-medium text-foreground">{bloco.titulo_detectado || "(sem título)"}</span>
            <Badge>{bloco.linhas.length} linhas</Badge>
          </div>
          <TextBlock value={bloco.linhas.join("\n")} />
        </div>
      ))}
    </div>
  );
};

const CategorySummary = ({ data }: { data: ClinicalData }) => {
  const categories = sortedEntries(countBy(data.chunks, (chunk) => chunk.clinical_category || "sem categoria"));
  if (!categories.length) return <EmptyState />;

  return (
    <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
      {categories.map(([category, total]) => (
        <div key={category} className="rounded-md border border-border bg-card p-3">
          <div className="truncate text-sm font-medium text-foreground">{category}</div>
          <div className="mt-1 font-mono text-xs text-muted-foreground">{total} fragmentos</div>
        </div>
      ))}
    </div>
  );
};

const ConceptList = ({ chunk }: { chunk: ClinicalChunk }) => {
  const concepts = toRecordArray(chunk.concepts_anchored);
  const audit = toRecordArray(chunk.concepts_audit);

  if (!concepts.length && !audit.length && !chunk.concepts_text) return <EmptyState />;

  return (
    <div className="space-y-3">
      {concepts.length ? (
        <div className="flex flex-wrap gap-2">
          {concepts.map((concept, index) => {
            const span = toRecord(concept.source_span);
            return (
              <span
                key={`${toText(concept.concept)}-${index}`}
                className="inline-flex max-w-full flex-col rounded-md border border-border bg-background px-3 py-2"
              >
                <span className="truncate text-xs font-medium text-foreground">
                  {toText(concept.concept) || emptyLabel}
                </span>
                {span.text ? (
                  <span className="mt-1 truncate font-mono text-[10px] text-muted-foreground">
                    {toText(span.text)}
                  </span>
                ) : null}
              </span>
            );
          })}
        </div>
      ) : (
        <TextBlock value={chunk.concepts_text} />
      )}
      {audit.length ? (
        <div className="grid gap-2 lg:grid-cols-2">
          {audit.map((item, index) => (
            <div key={`${toText(item.raw_line)}-${index}`} className="rounded-md border border-border bg-background p-3">
              <div className="flex items-center justify-between gap-2">
                <div className="truncate text-xs font-medium text-foreground">
                  {toText(item.concept || item.raw_line) || emptyLabel}
                </div>
                <Badge tone={item.accepted === false ? "warning" : "success"}>
                  {item.accepted === false ? "rejeitado" : "aceito"}
                </Badge>
              </div>
              {item.reason ? (
                <div className="mt-2 font-mono text-[10px] text-muted-foreground">{toText(item.reason)}</div>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
};

const EntityRow = ({ entity }: { entity: ClinicalEntity }) => {
  const fhirMapping = entity.fhir_mapping || {};
  const disabled = fhirMapping.disabled === true && fhirMapping.resource_type == null;
  const confidence =
    typeof entity.context_confidence === "number" && Number.isFinite(entity.context_confidence)
      ? `${Math.round(entity.context_confidence * 100)}%`
      : "--";

  return (
    <div className="rounded-md border border-border bg-background p-3">
      <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
        <div className="min-w-0">
          <div className="truncate text-sm font-medium text-foreground">
            {entity.surface_span || entity.original_text || emptyLabel}
          </div>
          <div className="mt-1 truncate text-xs text-muted-foreground">
            {entity.normalized_entity || entity.normalized_text || entity.source_concept || emptyLabel}
          </div>
        </div>
        <div className="flex shrink-0 flex-wrap gap-1">
          <Badge tone={entity.assertion_status === "absent" ? "warning" : "success"}>
            {entity.assertion_status || "unknown"}
          </Badge>
          <Badge>{entity.semantic_type || "semantic_type"}</Badge>
          <Badge>{entity.semantic_role || "semantic_role"}</Badge>
        </div>
      </div>
      <div className="mt-3 grid gap-2 font-mono text-[11px] text-muted-foreground md:grid-cols-4">
        <span className="truncate">cue: {entity.cue_text || "--"}</span>
        <span>conf: {confidence}</span>
        <span className="truncate">temp: {entity.temporality || "--"}</span>
        <span className="truncate">FHIR: {disabled ? "disabled" : fhirMapping.resource_type || "--"}</span>
      </div>
      {entity.blocking_reason || entity.review_reason ? (
        <div className="mt-2 font-mono text-[11px] text-muted-foreground">
          {entity.blocking_reason || entity.review_reason}
        </div>
      ) : null}
    </div>
  );
};

const SnomedCodingRow = ({ coding }: { coding: JsonRecord }) => (
  <div className="rounded-md border border-border bg-card p-3">
    <div className="flex flex-col gap-2 md:flex-row md:items-start md:justify-between">
      <div className="min-w-0">
        <div className="truncate font-mono text-sm text-foreground">{toText(coding.code) || "--"}</div>
        <div className="mt-1 truncate text-xs text-muted-foreground">
          {toText(coding.display || coding.source_concept) || emptyLabel}
        </div>
      </div>
      {coding.assertion_status ? <Badge>{toText(coding.assertion_status)}</Badge> : null}
    </div>
    {coding.full ? (
      <div className="mt-2 truncate font-mono text-[11px] text-muted-foreground">{toText(coding.full)}</div>
    ) : null}
  </div>
);

const PipelineView = ({ data }: PipelineViewProps) => {
  const [activeStage, setActiveStage] = useState<PipelineStage>("preprocess");
  const [showDiff, setShowDiff] = useState(false);

  const renderPreprocess = () => (
    <NodePanel
      stage="preprocess"
      summary={[
        { label: "caracteres", value: data.clinical_text_raw.length },
        { label: "blocos", value: data.blocos.length },
        { label: "linhas", value: getBlockLineCount(data) },
        { label: "fragmentos atuais", value: data.chunks.length },
      ]}
    >
      <div className="space-y-4">
        <SectionTitle icon={<GitBranch className="h-3.5 w-3.5" />} title="Entrada bruta" />
        <TextBlock value={data.clinical_text_raw} />
        <SectionTitle icon={<ListChecks className="h-3.5 w-3.5" />} title="Blocos estruturais" />
        <BlockList data={data} />
      </div>
    </NodePanel>
  );

  const renderAnonymize = () => (
    <NodePanel
      stage="anonymize"
      summary={[
        { label: "caracteres", value: data.clinical_text.length },
        { label: "PHI mapeados", value: Object.keys(data.phi_map || {}).length },
        { label: "blocos anonimizados", value: data.blocos.length },
        { label: "diff", value: showDiff ? "ativo" : "oculto" },
      ]}
    >
      <div className="space-y-4">
        <SectionTitle
          icon={<Shield className="h-3.5 w-3.5" />}
          title="Texto anonimizado"
          right={
            <button
              onClick={() => setShowDiff((current) => !current)}
              className="inline-flex items-center gap-1.5 rounded-md px-2 py-1 font-mono text-xs text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
            >
              <Eye className="h-3 w-3" />
              {showDiff ? "Ocultar diff" : "Mostrar diff"}
            </button>
          }
        />
        {showDiff ? (
          <DiffViewer
            original={data.clinical_text_raw}
            modified={data.clinical_text}
            labelOriginal="Bruto"
            labelModified="Anonimizado"
          />
        ) : (
          <TextBlock value={data.clinical_text} />
        )}
        {Object.keys(data.phi_map || {}).length ? (
          <JsonBlock value={data.phi_map} />
        ) : null}
      </div>
    </NodePanel>
  );

  const renderSegment = () => (
    <NodePanel
      stage="segment"
      summary={[
        { label: "fragmentos", value: data.chunks.length },
        {
          label: "parágrafos",
          value: new Set(data.chunks.map((chunk) => chunk.paragrafo || "sem parágrafo")).size,
        },
        { label: "com erro", value: getChunkErrors(data), tone: getChunkErrors(data) ? "error" : "success" },
        { label: "status", value: data.chunks.length ? "segmentado" : "pendente" },
      ]}
    >
      <div className="space-y-3">
        {data.chunks.length ? (
          data.chunks.map((chunk) => (
            <ChunkShell key={chunk.chunk_id || chunk.id} chunk={chunk}>
              <div className="grid gap-3 lg:grid-cols-2">
                <div>
                  <div className="mb-2 font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                    Raw
                  </div>
                  <TextBlock value={chunk.raw} />
                </div>
                <div>
                  <div className="mb-2 font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                    Anon
                  </div>
                  <TextBlock value={chunk.anon} />
                </div>
              </div>
            </ChunkShell>
          ))
        ) : (
          <EmptyState />
        )}
      </div>
    </NodePanel>
  );

  const renderCategorize = () => (
    <NodePanel
      stage="categorize"
      summary={[
        { label: "fragmentos", value: data.chunks.length },
        {
          label: "categorias",
          value: sortedEntries(countBy(data.chunks, (chunk) => chunk.clinical_category || "sem categoria")).length,
        },
        { label: "sem categoria", value: data.chunks.filter((chunk) => !chunk.clinical_category).length },
        { label: "com erro", value: getChunkErrors(data), tone: getChunkErrors(data) ? "error" : "success" },
      ]}
    >
      <div className="space-y-4">
        <SectionTitle icon={<Tags className="h-3.5 w-3.5" />} title="Distribuição de categorias" />
        <CategorySummary data={data} />
        <div className="space-y-2">
          {data.chunks.map((chunk) => (
            <div key={chunk.chunk_id || chunk.id} className="rounded-md border border-border bg-card p-3">
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                <span className="font-mono text-xs text-muted-foreground">Fragmento #{chunk.id}</span>
                <Badge>{chunk.clinical_category || "sem categoria"}</Badge>
              </div>
              <TextBlock value={chunk.anon} />
            </div>
          ))}
        </div>
      </div>
    </NodePanel>
  );

  const renderNormalize = () => (
    <NodePanel
      stage="normalize"
      summary={[
        { label: "normalizados", value: data.chunks.filter((chunk) => chunk.normalized).length },
        { label: "pendentes", value: data.chunks.filter((chunk) => !chunk.normalized).length },
        { label: "fragmentos", value: data.chunks.length },
        { label: "com erro", value: getChunkErrors(data), tone: getChunkErrors(data) ? "error" : "success" },
      ]}
    >
      <div className="space-y-3">
        {data.chunks.length ? (
          data.chunks.map((chunk) => (
            <ChunkShell key={chunk.chunk_id || chunk.id} chunk={chunk}>
              <div className="grid gap-3 lg:grid-cols-2">
                <div>
                  <div className="mb-2 font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                    Anon
                  </div>
                  <TextBlock value={chunk.anon} />
                </div>
                <div>
                  <div className="mb-2 font-mono text-[10px] uppercase tracking-wider text-muted-foreground">
                    Normalized
                  </div>
                  <TextBlock value={chunk.normalized} />
                </div>
              </div>
            </ChunkShell>
          ))
        ) : (
          <EmptyState />
        )}
      </div>
    </NodePanel>
  );

  const renderConcepts = () => {
    const anchoredCount = data.chunks.reduce((total, chunk) => total + toRecordArray(chunk.concepts_anchored).length, 0);
    const auditItems = data.chunks.flatMap((chunk) => toRecordArray(chunk.concepts_audit));
    const rejected = auditItems.filter((item) => item.accepted === false).length;

    return (
      <NodePanel
        stage="concepts"
        summary={[
          { label: "conceitos", value: anchoredCount },
          { label: "auditoria", value: auditItems.length },
          { label: "rejeitados", value: rejected, tone: rejected ? "warning" : "success" },
          { label: "fragmentos", value: data.chunks.length },
        ]}
      >
        <div className="space-y-3">
          {data.chunks.length ? (
            data.chunks.map((chunk) => (
              <ChunkShell key={chunk.chunk_id || chunk.id} chunk={chunk}>
                <ConceptList chunk={chunk} />
              </ChunkShell>
            ))
          ) : (
            <EmptyState />
          )}
        </div>
      </NodePanel>
    );
  };

  const renderAssertion = () => {
    const entities = getAllEntities(data);
    const statusCounts = sortedEntries(countBy(entities, (entity) => entity.assertion_status || "unknown"));
    const reviewCount = entities.filter((entity) => entity.requires_human_review).length;
    const fhirDisabled = entities.filter((entity) => {
      const mapping = entity.fhir_mapping || {};
      return mapping.disabled === true && mapping.resource_type == null;
    }).length;

    return (
      <NodePanel
        stage="assertion_detection"
        summary={[
          { label: "entidades", value: entities.length },
          { label: "revisão", value: reviewCount, tone: reviewCount ? "warning" : "success" },
          { label: "FHIR disabled", value: fhirDisabled, tone: fhirDisabled ? "warning" : "success" },
          { label: "classes", value: statusCounts.length },
        ]}
      >
        <div className="space-y-4">
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-4">
            {statusCounts.map(([status, total]) => (
              <div key={status} className="rounded-md border border-border bg-card p-3">
                <div className="truncate text-sm font-medium text-foreground">{status}</div>
                <div className="mt-1 font-mono text-xs text-muted-foreground">{total} entidades</div>
              </div>
            ))}
          </div>
          <div className="space-y-3">
            {data.chunks.map((chunk) => (
              <ChunkShell key={chunk.chunk_id || chunk.id} chunk={chunk}>
                {(chunk.clinical_entities || []).length ? (
                  <div className="space-y-2">
                    {(chunk.clinical_entities || []).map((entity, index) => (
                      <EntityRow key={`${entity.entity_id || entity.surface_span || "entity"}-${index}`} entity={entity} />
                    ))}
                  </div>
                ) : (
                  <EmptyState label="Sem entidades contextualizadas" />
                )}
              </ChunkShell>
            ))}
          </div>
        </div>
      </NodePanel>
    );
  };

  const renderSnomed = () => {
    const codings = getAllSnomedCodings(data);
    const audit = getAllSnomedAudit(data);
    const rejected = audit.filter((item) => item.accepted === false).length;
    const accepted = audit.filter((item) => item.accepted === true).length;

    return (
      <NodePanel
        stage="snomed"
        summary={[
          { label: "códigos", value: codings.length },
          { label: "aceitos", value: accepted, tone: "success" },
          { label: "rejeitados", value: rejected, tone: rejected ? "warning" : "success" },
          { label: "auditoria", value: audit.length },
        ]}
      >
        <div className="space-y-4">
          <SectionTitle icon={<CheckCircle2 className="h-3.5 w-3.5" />} title="Codificações selecionadas" />
          {codings.length ? (
            <div className="grid gap-2 lg:grid-cols-2">
              {codings.map((coding, index) => (
                <SnomedCodingRow key={`${toText(coding.entity_id)}-${toText(coding.code)}-${index}`} coding={coding} />
              ))}
            </div>
          ) : (
            <EmptyState />
          )}
          {audit.length ? (
            <>
              <SectionTitle icon={<AlertTriangle className="h-3.5 w-3.5" />} title="Auditoria SNOMED" />
              <div className="grid gap-2 lg:grid-cols-2">
                {audit.map((item, index) => (
                  <div key={`${toText(item.entity_id)}-${index}`} className="rounded-md border border-border bg-card p-3">
                    <div className="flex items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium text-foreground">
                          {toText(item.concept) || emptyLabel}
                        </div>
                        <div className="mt-1 truncate font-mono text-[11px] text-muted-foreground">
                          {toText(item.code || item.reason) || "--"}
                        </div>
                      </div>
                      <Badge tone={item.accepted === false ? "warning" : "success"}>
                        {item.accepted === false ? "rejeitado" : "aceito"}
                      </Badge>
                    </div>
                  </div>
                ))}
              </div>
            </>
          ) : null}
        </div>
      </NodePanel>
    );
  };

  const renderFhir = () => {
    const resources = getFhirResources(data);
    const persistence = data.processing_metadata?.persistence || {};
    const ok = persistence.ok === true;
    const failed = persistence.ok === false;

    return (
      <NodePanel
        stage="fhir"
        summary={[
          { label: "recursos", value: resources.length },
          { label: "persistência", value: ok ? "ok" : failed ? "falhou" : "sem status", tone: ok ? "success" : failed ? "error" : "default" },
          { label: "fragmentos", value: data.chunks.length },
          { label: "metadados", value: Object.keys(data.processing_metadata || {}).length },
        ]}
      >
        <div className="space-y-4">
          <SectionTitle icon={<FileCode2 className="h-3.5 w-3.5" />} title="FHIR estruturado" />
          {resources.length ? (
            <div className="space-y-3">
              {resources.map(({ chunk, resource }) => (
                <ChunkShell key={chunk.chunk_id || chunk.id} chunk={chunk}>
                  <JsonBlock value={resource} />
                </ChunkShell>
              ))}
            </div>
          ) : (
            <EmptyState />
          )}
          {Object.keys(persistence).length ? (
            <div className="space-y-2">
              <SectionTitle icon={<FileCode2 className="h-3.5 w-3.5" />} title="Persistência" />
              <JsonBlock value={persistence} />
            </div>
          ) : null}
        </div>
      </NodePanel>
    );
  };

  const renderStageContent = () => {
    switch (activeStage) {
      case "preprocess":
        return renderPreprocess();
      case "anonymize":
        return renderAnonymize();
      case "segment":
        return renderSegment();
      case "categorize":
        return renderCategorize();
      case "normalize":
        return renderNormalize();
      case "concepts":
        return renderConcepts();
      case "assertion_detection":
        return renderAssertion();
      case "snomed":
        return renderSnomed();
      case "fhir":
        return renderFhir();
      default:
        return renderPreprocess();
    }
  };

  return (
    <div className="space-y-4">
      <StageSelector activeStage={activeStage} onStageChange={setActiveStage} />
      <div className="overflow-y-auto">{renderStageContent()}</div>
    </div>
  );
};

export default PipelineView;

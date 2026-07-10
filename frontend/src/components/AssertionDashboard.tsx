import { ClinicalData, AssertionMetricSet, ClinicalEntity } from "@/types/clinical";
import type { ReactNode } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Gauge,
  ListTree,
  ShieldOff,
  Tags,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  XAxis,
  YAxis,
} from "recharts";
import { ChartContainer, ChartTooltip, ChartTooltipContent } from "@/components/ui/chart";

interface AssertionDashboardProps {
  data: ClinicalData;
}

type MetricCard = {
  label: string;
  value: string;
  detail?: string;
  icon: ReactNode;
  tone?: "default" | "success" | "warning" | "error";
};

type ChartDatum = {
  label: string;
  value: number;
  fill?: string;
};

const CHART_COLORS = [
  "hsl(var(--foreground))",
  "hsl(var(--muted-foreground))",
  "hsl(var(--status-success))",
  "hsl(var(--status-warning))",
  "hsl(var(--status-error))",
  "hsl(var(--accent-foreground))",
];

const chartConfig = {
  value: {
    label: "Quantidade",
    color: "hsl(var(--foreground))",
  },
  total_entities: {
    label: "Entidades",
    color: "hsl(var(--foreground))",
  },
  critical_context_errors: {
    label: "Erros críticos",
    color: "hsl(var(--status-error))",
  },
};

const ENGINEERING_KEYS: Array<keyof AssertionMetricSet> = [
  "total_entities",
  "reviewed_entities",
  "fhir_blocked_count",
  "missing_snomed_candidate",
  "assertion_conflicts",
  "scope_errors",
  "low_confidence_entities",
  "cue_inside_entity_span_count",
  "scope_crossed_list_separator_count",
  "scope_crossed_section_boundary_count",
  "metadata_mapped_to_fhir_count",
  "absent_condition_confirmed_count",
  "negated_procedure_completed_count",
  "empty_chunk_id_count",
  "critical_context_errors",
  "fhir_disabled_count",
  "section_header_count",
  "qualifier_count",
  "body_site_isolated_count",
  "semantic_type_corrected_count",
];

const toNumber = (value: unknown): number => {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (typeof value === "string" && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : 0;
  }
  return 0;
};

const formatNumber = (value: unknown): string => {
  return new Intl.NumberFormat("pt-BR", { maximumFractionDigits: 0 }).format(toNumber(value));
};

const formatPercent = (value: unknown): string => {
  const numeric = toNumber(value);
  return new Intl.NumberFormat("pt-BR", {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(numeric);
};

const flattenEntities = (data: ClinicalData): ClinicalEntity[] => {
  return data.chunks.flatMap((chunk) => chunk.clinical_entities || []);
};

const aggregateChunkMetrics = (data: ClinicalData): AssertionMetricSet => {
  const aggregate: AssertionMetricSet = {};
  for (const key of ENGINEERING_KEYS) {
    aggregate[key] = data.chunks.reduce((sum, chunk) => {
      const metrics = chunk.context_metrics?.engineering || chunk.context_metrics || {};
      return sum + toNumber(metrics[key]);
    }, 0);
  }

  const total = toNumber(aggregate.total_entities);
  aggregate.review_rate = total ? toNumber(aggregate.reviewed_entities) / total : 0;

  const fhirDisabledCount = flattenEntities(data).filter((entity) => {
    const mapping = entity.fhir_mapping || {};
    return mapping.disabled === true && mapping.resource_type == null;
  }).length;
  if (!aggregate.fhir_disabled_count && fhirDisabledCount) {
    aggregate.fhir_disabled_count = fhirDisabledCount;
  }

  return aggregate;
};

const getApiMetrics = (data: ClinicalData): AssertionMetricSet => {
  return (
    data.processing_metadata?.assertion_detection?.engineering_metrics ||
    data.processing_metadata?.context_metrics ||
    aggregateChunkMetrics(data)
  );
};

const countBy = (entities: ClinicalEntity[], key: keyof ClinicalEntity): Record<string, number> => {
  return entities.reduce<Record<string, number>>((acc, entity) => {
    const label = String(entity[key] || "unknown");
    acc[label] = (acc[label] || 0) + 1;
    return acc;
  }, {});
};

const sortedEntries = (items: Record<string, number>): Array<[string, number]> => {
  return Object.entries(items).sort((a, b) => b[1] - a[1]);
};

const toChartData = (items: Array<[string, number]>, limit = 8): ChartDatum[] => {
  return items.slice(0, limit).map(([label, value], index) => ({
    label,
    value,
    fill: CHART_COLORS[index % CHART_COLORS.length],
  }));
};

const metricToneClass = (tone: MetricCard["tone"]): string => {
  if (tone === "success") return "border-status-success/40 bg-status-success/10";
  if (tone === "warning") return "border-status-warning/40 bg-status-warning/10";
  if (tone === "error") return "border-status-error/40 bg-status-error/10";
  return "border-border bg-card";
};

const MetricTile = ({ metric }: { metric: MetricCard }) => (
  <div className={`min-h-[92px] rounded-md border p-3 ${metricToneClass(metric.tone)}`}>
    <div className="flex items-center justify-between gap-3">
      <span className="text-[10px] font-mono uppercase tracking-wider text-muted-foreground">
        {metric.label}
      </span>
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-md bg-background text-muted-foreground">
        {metric.icon}
      </span>
    </div>
    <div className="mt-3 text-2xl font-semibold tabular-nums text-foreground">
      {metric.value}
    </div>
    {metric.detail ? (
      <div className="mt-1 truncate text-[11px] font-mono text-muted-foreground">
        {metric.detail}
      </div>
    ) : null}
  </div>
);

const ChartPanel = ({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
}) => (
  <div className="rounded-md border border-border bg-card p-3">
    <div className="mb-3 flex items-start justify-between gap-3">
      <div>
        <div className="text-xs font-mono uppercase tracking-wider text-muted-foreground">
          {title}
        </div>
        {subtitle ? (
          <div className="mt-1 text-[11px] font-mono text-muted-foreground">
            {subtitle}
          </div>
        ) : null}
      </div>
    </div>
    {children}
  </div>
);

const EmptyChart = () => (
  <div className="flex h-[220px] items-center justify-center rounded-md border border-dashed border-border text-xs font-mono text-muted-foreground">
    Sem dados
  </div>
);

const DonutChart = ({ data }: { data: ChartDatum[] }) => {
  if (!data.length) return <EmptyChart />;
  const total = data.reduce((sum, item) => sum + item.value, 0);
  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_180px]">
      <ChartContainer config={chartConfig} className="h-[220px] w-full">
        <PieChart>
          <ChartTooltip content={<ChartTooltipContent hideLabel />} />
          <Pie
            data={data}
            dataKey="value"
            nameKey="label"
            innerRadius={58}
            outerRadius={88}
            paddingAngle={2}
            strokeWidth={0}
          >
            {data.map((item) => (
              <Cell key={item.label} fill={item.fill} />
            ))}
          </Pie>
        </PieChart>
      </ChartContainer>
      <div className="space-y-2 self-center">
        {data.map((item) => (
          <div key={item.label} className="flex items-center justify-between gap-2 text-xs">
            <span className="flex min-w-0 items-center gap-2">
              <span className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: item.fill }} />
              <span className="truncate font-mono text-foreground">{item.label}</span>
            </span>
            <span className="shrink-0 font-mono text-muted-foreground">
              {item.value} · {total ? Math.round((item.value / total) * 100) : 0}%
            </span>
          </div>
        ))}
      </div>
    </div>
  );
};

const HorizontalBars = ({ data }: { data: ChartDatum[] }) => {
  if (!data.length) return <EmptyChart />;
  return (
    <ChartContainer config={chartConfig} className="h-[260px] w-full">
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 16, top: 8, bottom: 8 }}>
        <CartesianGrid horizontal={false} strokeDasharray="3 3" />
        <XAxis type="number" allowDecimals={false} tickLine={false} axisLine={false} />
        <YAxis
          dataKey="label"
          type="category"
          width={118}
          tickLine={false}
          axisLine={false}
          tick={{ fontSize: 11 }}
        />
        <ChartTooltip content={<ChartTooltipContent hideLabel />} />
        <Bar dataKey="value" radius={[0, 4, 4, 0]}>
          {data.map((item) => (
            <Cell key={item.label} fill={item.fill} />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  );
};

const VerticalBars = ({ data }: { data: ChartDatum[] }) => {
  if (!data.length) return <EmptyChart />;
  return (
    <ChartContainer config={chartConfig} className="h-[240px] w-full">
      <BarChart data={data} margin={{ left: 8, right: 8, top: 8, bottom: 8 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 10 }} />
        <YAxis allowDecimals={false} width={32} tickLine={false} axisLine={false} />
        <ChartTooltip content={<ChartTooltipContent hideLabel />} />
        <Bar dataKey="value" radius={[4, 4, 0, 0]}>
          {data.map((item) => (
            <Cell key={item.label} fill={item.fill} />
          ))}
        </Bar>
      </BarChart>
    </ChartContainer>
  );
};

const ChunkBars = ({
  data,
}: {
  data: Array<{ label: string; total_entities: number; critical_context_errors: number }>;
}) => {
  if (!data.length) return <EmptyChart />;
  return (
    <ChartContainer config={chartConfig} className="h-[240px] w-full">
      <BarChart data={data} margin={{ left: 8, right: 8, top: 8, bottom: 8 }}>
        <CartesianGrid vertical={false} strokeDasharray="3 3" />
        <XAxis dataKey="label" tickLine={false} axisLine={false} tick={{ fontSize: 10 }} />
        <YAxis allowDecimals={false} width={32} tickLine={false} axisLine={false} />
        <ChartTooltip content={<ChartTooltipContent />} />
        <Bar dataKey="total_entities" fill="var(--color-total_entities)" radius={[4, 4, 0, 0]} />
        <Bar dataKey="critical_context_errors" fill="var(--color-critical_context_errors)" radius={[4, 4, 0, 0]} />
      </BarChart>
    </ChartContainer>
  );
};

const EntityRow = ({ entity }: { entity: ClinicalEntity }) => {
  const confidence =
    typeof entity.context_confidence === "number"
      ? `${Math.round(entity.context_confidence * 100)}%`
      : "--";

  return (
    <div className="grid gap-2 rounded-md border border-border bg-card px-3 py-2 text-xs md:grid-cols-[1.2fr_1.2fr_0.9fr_0.9fr_0.7fr]">
      <div className="min-w-0">
        <div className="truncate font-mono text-foreground">{entity.surface_span || entity.original_text || "--"}</div>
        <div className="truncate font-mono text-muted-foreground">{entity.entity_id || entity.chunk_id || "--"}</div>
      </div>
      <div className="min-w-0">
        <div className="truncate text-foreground">{entity.normalized_entity || entity.normalized_text || "--"}</div>
        <div className="truncate font-mono text-muted-foreground">{entity.semantic_type || "--"}</div>
      </div>
      <div className="font-mono text-foreground">{entity.assertion_status || "--"}</div>
      <div className="font-mono text-muted-foreground">{entity.semantic_role || "--"}</div>
      <div className="font-mono text-muted-foreground">{confidence}</div>
    </div>
  );
};

const AssertionDashboard = ({ data }: AssertionDashboardProps) => {
  const entities = flattenEntities(data);
  const metrics = getApiMetrics(data);
  const totalEntities = toNumber(metrics.total_entities) || entities.length;
  const criticalErrors = toNumber(metrics.critical_context_errors);
  const reviewRate = toNumber(metrics.review_rate);
  const statuses = sortedEntries(countBy(entities, "assertion_status"));
  const semanticTypes = sortedEntries(countBy(entities, "semantic_type"));
  const roles = sortedEntries(countBy(entities, "semantic_role"));
  const statusChartData = toChartData(statuses);
  const semanticTypeChartData = toChartData(semanticTypes);
  const roleChartData = toChartData(roles);
  const operationalChartData = toChartData([
    ["erros críticos", toNumber(metrics.critical_context_errors)],
    ["escopo", toNumber(metrics.scope_errors)],
    ["conflitos", toNumber(metrics.assertion_conflicts)],
    ["baixa confiança", toNumber(metrics.low_confidence_entities)],
    ["sem chunk_id", toNumber(metrics.empty_chunk_id_count)],
    ["FHIR bloqueado", toNumber(metrics.fhir_blocked_count)],
  ]);
  const chunkChartData = data.chunks.map((chunk) => {
    const chunkMetrics = chunk.context_metrics?.engineering || chunk.context_metrics || {};
    return {
      label: `#${chunk.chunk_id || chunk.id}`,
      total_entities: toNumber(chunkMetrics.total_entities) || (chunk.clinical_entities || []).length,
      critical_context_errors: toNumber(chunkMetrics.critical_context_errors),
    };
  });

  const cards: MetricCard[] = [
    {
      label: "Entidades",
      value: formatNumber(totalEntities),
      detail: `${data.chunks.length} fragmentos`,
      icon: <Activity className="h-3.5 w-3.5" />,
    },
    {
      label: "Revisão",
      value: formatPercent(reviewRate),
      detail: `${formatNumber(metrics.reviewed_entities)} entidades`,
      icon: <Gauge className="h-3.5 w-3.5" />,
      tone: reviewRate > 0.15 ? "warning" : "default",
    },
    {
      label: "Erros críticos",
      value: formatNumber(criticalErrors),
      detail: `${formatNumber(metrics.scope_errors)} erros de escopo`,
      icon: criticalErrors > 0 ? <AlertTriangle className="h-3.5 w-3.5" /> : <CheckCircle2 className="h-3.5 w-3.5" />,
      tone: criticalErrors > 0 ? "error" : "success",
    },
    {
      label: "FHIR",
      value: formatNumber(metrics.fhir_disabled_count),
      detail: "desabilitado nesta etapa",
      icon: <ShieldOff className="h-3.5 w-3.5" />,
      tone: "success",
    },
    {
      label: "Cabeçalhos",
      value: formatNumber(metrics.section_header_count),
      detail: "semantic_role",
      icon: <ListTree className="h-3.5 w-3.5" />,
    },
    {
      label: "Qualificadores",
      value: formatNumber(metrics.qualifier_count),
      detail: "contexto não isolado",
      icon: <CircleDashed className="h-3.5 w-3.5" />,
    },
    {
      label: "Correções",
      value: formatNumber(metrics.semantic_type_corrected_count),
      detail: "tipo semântico",
      icon: <Tags className="h-3.5 w-3.5" />,
    },
    {
      label: "Baixa confiança",
      value: formatNumber(metrics.low_confidence_entities),
      detail: "context_confidence",
      icon: <AlertTriangle className="h-3.5 w-3.5" />,
      tone: toNumber(metrics.low_confidence_entities) > 0 ? "warning" : "default",
    },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-1 md:flex-row md:items-end md:justify-between">
        <div>
          <h3 className="text-xs font-mono uppercase tracking-wider text-muted-foreground">
            Dashboard Assertion
          </h3>
          <div className="mt-1 text-sm text-foreground">
            Métricas de contexto clínico
          </div>
        </div>
        <div className="text-xs font-mono text-muted-foreground">
          API: /pipeline/latest
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {cards.map((metric) => (
          <MetricTile key={metric.label} metric={metric} />
        ))}
      </div>

      <div className="grid gap-3 xl:grid-cols-2">
        <ChartPanel title="Assertion Status" subtitle="Distribuição de presença, ausência e incerteza">
          <DonutChart data={statusChartData} />
        </ChartPanel>
        <ChartPanel title="Entidades por Chunk" subtitle="Volume contextualizado e erros críticos por fragmento">
          <ChunkBars data={chunkChartData} />
        </ChartPanel>
      </div>

      <div className="grid gap-3 xl:grid-cols-3">
        <ChartPanel title="Semantic Type" subtitle="Tipos semânticos normalizados">
          <HorizontalBars data={semanticTypeChartData} />
        </ChartPanel>
        <ChartPanel title="Semantic Role" subtitle="Função clínica ou contextual">
          <HorizontalBars data={roleChartData} />
        </ChartPanel>
        <ChartPanel title="Sinais Operacionais" subtitle="Inconsistências e bloqueios internos">
          <VerticalBars data={operationalChartData} />
        </ChartPanel>
      </div>

      <div className="space-y-2">
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-xs font-mono uppercase tracking-wider text-muted-foreground">
            Entidades contextualizadas
          </h3>
          <span className="text-xs font-mono text-muted-foreground">{entities.length}</span>
        </div>
        <div className="space-y-2">
          {entities.length ? (
            entities.slice(0, 24).map((entity, index) => (
              <EntityRow key={`${entity.entity_id || entity.surface_span || "entity"}-${index}`} entity={entity} />
            ))
          ) : (
            <div className="rounded-md border border-border bg-card p-4 text-xs font-mono text-muted-foreground">
              Sem entidades
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default AssertionDashboard;

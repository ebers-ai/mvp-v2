"use client";

import { useEffect, useMemo, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { fetchArtifact } from "../../lib/api";
import type { ArtifactReference, WorkflowRun } from "../../lib/types";
import {
  asArray,
  asObject,
  durationLabel,
  reviewStageCount,
  schemaLabels,
  stageLabel,
  textValue,
  type JsonObject
} from "../../lib/workflow";

type ChartDatum = {
  label: string;
  value: number;
  fill: string;
  display?: string;
};

const CHART_COLORS = ["var(--chart-1)", "var(--chart-2)", "var(--chart-3)", "var(--chart-4)", "var(--chart-5)", "var(--chart-6)"];

const durationMs = (startedAt: string | null, finishedAt: string | null) => {
  if (!startedAt || !finishedAt) return 0;
  return Math.max(0, new Date(finishedAt).getTime() - new Date(startedAt).getTime());
};

const countBy = (rows: JsonObject[], key: string): ChartDatum[] => {
  const counts = rows.reduce<Record<string, number>>((acc, row) => {
    const label = textValue(row[key] || "unknown");
    acc[label] = (acc[label] || 0) + 1;
    return acc;
  }, {});
  return Object.entries(counts)
    .sort((left, right) => right[1] - left[1])
    .map(([label, value], index) => ({ label, value, fill: CHART_COLORS[index % CHART_COLORS.length] }));
};

function ChartPanel({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <section className="chart-panel">
      <div className="chart-header">
        <div>
          <div className="mono-label">{title}</div>
          {subtitle ? <p>{subtitle}</p> : null}
        </div>
      </div>
      {children}
    </section>
  );
}

function EmptyChart({ text = "Sem dados suficientes" }: { text?: string }) {
  return <div className="empty-chart">{text}</div>;
}

function Donut({ data }: { data: ChartDatum[] }) {
  if (!data.length) return <EmptyChart text="AssertionResultSet ainda não disponível." />;
  const total = data.reduce((sum, item) => sum + item.value, 0);
  return (
    <div className="donut-layout">
      <ResponsiveContainer height={230} width="100%">
        <PieChart>
          <Tooltip formatter={(value: number, name: string) => [`${value}`, name]} />
          <Pie data={data} dataKey="value" innerRadius={58} nameKey="label" outerRadius={88} paddingAngle={2} strokeWidth={0}>
            {data.map((item) => (
              <Cell fill={item.fill} key={item.label} />
            ))}
          </Pie>
        </PieChart>
      </ResponsiveContainer>
      <div className="chart-legend">
        {data.map((item) => (
          <div key={item.label}>
            <span style={{ background: item.fill }} />
            <strong>{item.label}</strong>
            <em>{item.value} · {total ? Math.round((item.value / total) * 100) : 0}%</em>
          </div>
        ))}
      </div>
    </div>
  );
}

function HorizontalBars({
  data,
  valueName = "Quantidade",
  formatValue
}: {
  data: ChartDatum[];
  valueName?: string;
  formatValue?: (value: number, item?: ChartDatum) => string;
}) {
  if (!data.length) return <EmptyChart />;
  return (
    <ResponsiveContainer height={Math.max(220, data.length * 34)} width="100%">
      <BarChart data={data} layout="vertical" margin={{ left: 12, right: 20, top: 8, bottom: 8 }}>
        <CartesianGrid horizontal={false} stroke="var(--border)" />
        <XAxis axisLine={false} dataKey="value" tick={{ fill: "var(--text-muted)", fontSize: 10 }} type="number" />
        <YAxis axisLine={false} dataKey="label" tick={{ fill: "var(--text-secondary)", fontSize: 11 }} tickLine={false} type="category" width={170} />
        <Tooltip
          cursor={{ fill: "var(--hover)" }}
          formatter={(value: number, _name: string, props: { payload?: ChartDatum }) => [
            formatValue ? formatValue(value, props.payload) : `${value}`,
            valueName
          ]}
        />
        <Bar dataKey="value" radius={[0, 6, 6, 0]}>
          {data.map((item) => (
            <Cell fill={item.fill} key={item.label} />
          ))}
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

export function WorkflowDashboard({ run, artifacts }: { run: WorkflowRun | null; artifacts: ArtifactReference[] }) {
  const [assertionPayload, setAssertionPayload] = useState<JsonObject | null>(null);
  const [assertionWarning, setAssertionWarning] = useState<string | null>(null);

  useEffect(() => {
    if (!run?.run_id || !run.artifacts.AssertionResultSet) {
      setAssertionPayload(null);
      return;
    }

    const controller = new AbortController();
    fetchArtifact(run.run_id, "AssertionResultSet", {
      signal: controller.signal,
      context: { run_id: run.run_id, correlation_id: run.correlation_id }
    })
      .then((content) => {
        setAssertionPayload(content.payload);
        setAssertionWarning(null);
      })
      .catch((error) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setAssertionPayload(null);
        setAssertionWarning("Assertions indisponíveis no momento.");
      });

    return () => controller.abort();
  }, [run?.correlation_id, run?.run_id, run?.artifacts.AssertionResultSet]);

  const assertionDistribution = useMemo(() => {
    const assertions = asArray(assertionPayload?.assertions).map(asObject);
    return countBy(assertions, "assertion_status");
  }, [assertionPayload]);

  const durationData = useMemo(
    () =>
      (run?.stages || [])
        .map((stage, index) => ({
          label: stageLabel(stage.stage),
          value: durationMs(stage.started_at, stage.finished_at),
          fill: stage.status === "running" ? CHART_COLORS[0] : CHART_COLORS[(index + 1) % CHART_COLORS.length],
          display: durationLabel(stage)
        }))
        .filter((item) => item.value > 0),
    [run]
  );

  const artifactData = useMemo(
    () =>
      artifacts.map((artifact, index) => ({
        label: schemaLabels[artifact.schema_name] || artifact.schema_name,
        value: 1,
        fill: CHART_COLORS[index % CHART_COLORS.length]
      })),
    [artifacts]
  );

  const completed = run?.stages.filter((stage) => stage.status === "completed").length || 0;
  const review = reviewStageCount(run);
  const reviewRate = completed ? review / completed : 0;

  return (
    <div className="dashboard-grid">
      <section className="dashboard-hero">
        <div>
          <div className="mono-label">Dashboard da run</div>
          <h3>{run ? "Métricas operacionais" : "Nenhuma run selecionada"}</h3>
          <p>Gráficos calculados a partir da execução atual, sem endpoint novo.</p>
        </div>
        <div className="dashboard-rate">
          <span>{Math.round(reviewRate * 100)}%</span>
          <small>review / concluídos</small>
        </div>
      </section>

      <ChartPanel subtitle={assertionWarning || "Distribuição por present, absent e possible."} title="Assertions">
        <Donut data={assertionDistribution} />
      </ChartPanel>

      <ChartPanel subtitle="Tempo medido entre início e fim de cada etapa." title="Duração por etapa">
        <HorizontalBars data={durationData} formatValue={(_, item) => item?.display || "-"} valueName="Duração" />
      </ChartPanel>

      <ChartPanel subtitle="Um artefato por schema produzido pela run." title="Artefatos por schema">
        <HorizontalBars data={artifactData} />
      </ChartPanel>
    </div>
  );
}

import { asArray, asObject, textValue, type JsonObject } from "../../../lib/workflow";

export function EmptyRendererState({ text = "Sem itens para exibir neste artefato." }: { text?: string }) {
  return <div className="empty compact-empty">{text}</div>;
}

export function Confidence({ value }: { value: unknown }) {
  const numeric = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(numeric)) return null;
  return <span className="confidence">{Math.round(numeric * 100)}%</span>;
}

export function PrimitiveSummary({ payload }: { payload: JsonObject }) {
  const entries = Object.entries(payload).filter(([, value]) => ["string", "number", "boolean"].includes(typeof value)).slice(0, 8);
  if (!entries.length) return null;
  return (
    <dl className="primitive-summary">
      {entries.map(([key, value]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd>{textValue(value)}</dd>
        </div>
      ))}
    </dl>
  );
}

export const rowsFrom = (payload: JsonObject, ...keys: string[]) => {
  for (const key of keys) {
    const rows = asArray(payload[key]);
    if (rows.length) return rows.map(asObject);
  }
  return [];
};


import { Code2 } from "lucide-react";

export function RawJsonEditor({
  draft,
  disabled,
  onDraftChange,
  onFormat
}: {
  draft: string;
  disabled: boolean;
  onDraftChange: (value: string) => void;
  onFormat: () => void;
}) {
  return (
    <details className="json-area">
      <summary>
        <Code2 size={14} />
        Editar JSON bruto
      </summary>
      <p>Opção avançada: o Django valida o contrato antes de aceitar a correção.</p>
      <button className="button small" disabled={disabled} onClick={onFormat}>
        Formatar JSON
      </button>
      <textarea value={draft} onChange={(event) => onDraftChange(event.target.value)} spellCheck={false} />
    </details>
  );
}


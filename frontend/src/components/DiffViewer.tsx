import { useMemo } from "react";

interface DiffViewerProps {
  original: string;
  modified: string;
  labelOriginal?: string;
  labelModified?: string;
}

const DiffViewer = ({
  original,
  modified,
  labelOriginal = "Original",
  labelModified = "Modificado",
}: DiffViewerProps) => {
  const diff = useMemo(() => {
    const origWords = original.split(/(\s+)/);
    const modWords = modified.split(/(\s+)/);
    const result: { type: "same" | "removed" | "added"; text: string }[] = [];

    const origSet = new Set(origWords);
    const modSet = new Set(modWords);

    // Simple word-level diff
    let i = 0,
      j = 0;
    while (i < origWords.length || j < modWords.length) {
      if (i < origWords.length && j < modWords.length && origWords[i] === modWords[j]) {
        result.push({ type: "same", text: origWords[i] });
        i++;
        j++;
      } else if (i < origWords.length && !modSet.has(origWords[i])) {
        result.push({ type: "removed", text: origWords[i] });
        i++;
      } else if (j < modWords.length && !origSet.has(modWords[j])) {
        result.push({ type: "added", text: modWords[j] });
        j++;
      } else {
        if (i < origWords.length) {
          result.push({ type: "removed", text: origWords[i] });
          i++;
        }
        if (j < modWords.length) {
          result.push({ type: "added", text: modWords[j] });
          j++;
        }
      }
    }

    return result;
  }, [original, modified]);

  return (
    <div className="space-y-3">
      <div className="flex gap-4 text-xs font-mono text-muted-foreground">
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-sm bg-diff-removed" />
          {labelOriginal}
        </span>
        <span className="flex items-center gap-1.5">
          <span className="inline-block h-2 w-2 rounded-sm bg-diff-added" />
          {labelModified}
        </span>
      </div>
      <div className="text-sm leading-relaxed font-mono p-3 rounded bg-secondary/50 border border-border">
        {diff.map((part, i) => {
          if (part.type === "removed") {
            return (
              <span key={i} className="bg-diff-removed text-diff-removed-text line-through">
                {part.text}
              </span>
            );
          }
          if (part.type === "added") {
            return (
              <span key={i} className="bg-diff-added text-diff-added-text">
                {part.text}
              </span>
            );
          }
          return <span key={i}>{part.text}</span>;
        })}
      </div>
    </div>
  );
};

export default DiffViewer;

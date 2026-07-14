"use client";

import { useMemo } from "react";

type DiffPart = {
  type: "same" | "removed" | "added";
  text: string;
};

const buildDiff = (original: string, modified: string): DiffPart[] => {
  const origWords = original.split(/(\s+)/);
  const modWords = modified.split(/(\s+)/);
  const result: DiffPart[] = [];
  const origSet = new Set(origWords);
  const modSet = new Set(modWords);

  let i = 0;
  let j = 0;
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
};

export function TextDiffViewer({
  original,
  modified,
  labelOriginal = "Antes",
  labelModified = "Depois"
}: {
  original: string;
  modified: string;
  labelOriginal?: string;
  labelModified?: string;
}) {
  const diff = useMemo(() => buildDiff(original, modified), [original, modified]);

  return (
    <div className="text-diff">
      <div className="diff-legend">
        <span>
          <i className="diff-swatch removed" />
          {labelOriginal}
        </span>
        <span>
          <i className="diff-swatch added" />
          {labelModified}
        </span>
      </div>
      <div className="diff-body">
        {diff.map((part, index) => {
          if (part.type === "removed") {
            return (
              <span className="diff-removed" key={`${part.type}-${index}`}>
                {part.text}
              </span>
            );
          }
          if (part.type === "added") {
            return (
              <span className="diff-added" key={`${part.type}-${index}`}>
                {part.text}
              </span>
            );
          }
          return <span key={`${part.type}-${index}`}>{part.text}</span>;
        })}
      </div>
    </div>
  );
}


// src/lib/stages/review-pre-process.tsx
"use client";

import React, { useState } from "react";
import { HitlStageRendererProps } from "./index"; // importa a interface do próprio arquivo index
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";

export const ReviewPreProcessStage: React.FC<HitlStageRendererProps> = ({
  stage,
  schema,
  onSubmit,
}) => {
  const original = schema.data?.original_text ?? "";
  const anonymized = schema.data?.anonymized_text ?? "";

  const [anonOk, setAnonOk] = useState(false);
  const [feedback, setFeedback] = useState("");

  return (
    <Card className="mt-4 p-4 space-y-3">
      <div>
        <h3 className="font-semibold text-sm">{schema.title ?? "Revisão de Anonimização"}</h3>
        {schema.description && (
          <p className="text-xs text-muted-foreground">{schema.description}</p>
        )}
      </div>

      <div className="grid gap-2 text-xs">
        <div>
          <div className="font-semibold mb-1">Texto original</div>
          <pre className="whitespace-pre-wrap bg-muted rounded-md p-2 max-h-40 overflow-auto">
            {original}
          </pre>
        </div>

        <div>
          <div className="font-semibold mb-1">Texto anonimizado</div>
          <pre className="whitespace-pre-wrap bg-muted rounded-md p-2 max-h-40 overflow-auto">
            {anonymized}
          </pre>
        </div>
      </div>

      <div className="space-y-2 pt-2 border-t">
        <label className="flex items-center gap-2 text-xs">
          <input
            type="checkbox"
            checked={anonOk}
            onChange={(e) => setAnonOk(e.target.checked)}
          />
          <span>Anonimização correta?</span>
        </label>

        <div className="space-y-1">
          <div className="text-xs font-semibold">Observações do médico</div>
          <textarea
            className="w-full text-xs rounded-md border bg-background p-2 min-h-[60px]"
            value={feedback}
            onChange={(e) => setFeedback(e.target.value)}
            placeholder="Se quiser, comente o que deve ser ajustado na anonimização..."
          />
        </div>

        <div className="flex justify-end pt-1">
          <Button
            size="sm"
            onClick={() =>
              onSubmit({
                stage,
                data: {
                  anon_ok: anonOk,
                  anon_feedback: feedback,
                  // se você quiser permitir edição de texto, pode mandar anonymized_edit aqui também
                },
              })
            }
          >
            Confirmar revisão
          </Button>
        </div>
      </div>
    </Card>
  );
};

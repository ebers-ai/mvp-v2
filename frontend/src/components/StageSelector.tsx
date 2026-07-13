import { PIPELINE_NODES, PipelineStage } from "@/types/clinical";
import { ChevronRight } from "lucide-react";

interface StageSelectorProps {
  activeStage: PipelineStage;
  onStageChange: (stage: PipelineStage) => void;
}

const StageSelector = ({ activeStage, onStageChange }: StageSelectorProps) => {
  return (
    <div className="flex items-center gap-0 overflow-x-auto pb-2 scrollbar-none">
      {PIPELINE_NODES.map((node, index) => (
        <div key={node.id} className="flex shrink-0 items-center">
          <button
            onClick={() => onStageChange(node.id)}
            title={node.id}
            className={`flex h-10 items-center gap-2 rounded-md px-3 text-left font-mono transition-colors duration-150 ${
              activeStage === node.id
                ? "bg-accent text-foreground"
                : "text-muted-foreground hover:bg-accent/50 hover:text-foreground"
            }`}
          >
            <span className="flex h-5 w-5 shrink-0 items-center justify-center rounded border border-border bg-background text-[10px]">
              {index + 1}
            </span>
            <span className="min-w-0">
              <span className="block text-xs leading-none">{node.label}</span>
              <span className="mt-1 hidden max-w-[120px] truncate text-[10px] leading-none text-muted-foreground lg:block">
                {node.id}
              </span>
            </span>
          </button>
          {index < PIPELINE_NODES.length - 1 && (
            <ChevronRight className="mx-0.5 h-3 w-3 shrink-0 text-muted-foreground/40" />
          )}
        </div>
      ))}
    </div>
  );
};

export default StageSelector;

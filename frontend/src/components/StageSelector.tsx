import { PIPELINE_STAGES, PipelineStage } from "@/types/clinical";
import { ChevronRight } from "lucide-react";

interface StageSelectorProps {
  activeStage: PipelineStage;
  onStageChange: (stage: PipelineStage) => void;
}

const StageSelector = ({ activeStage, onStageChange }: StageSelectorProps) => {
  return (
    <div className="flex items-center gap-0 overflow-x-auto pb-2 scrollbar-none">
      {PIPELINE_STAGES.map((stage, index) => (
        <div key={stage} className="flex items-center shrink-0">
          <button
            onClick={() => onStageChange(stage)}
            className={`px-3 py-1.5 text-xs font-mono rounded transition-colors duration-150 ${
              activeStage === stage
                ? "bg-accent text-foreground"
                : "text-muted-foreground hover:text-foreground hover:bg-accent/50"
            }`}
          >
            {stage}
          </button>
          {index < PIPELINE_STAGES.length - 1 && (
            <ChevronRight className="h-3 w-3 text-muted-foreground/40 shrink-0 mx-0.5" />
          )}
        </div>
      ))}
    </div>
  );
};

export default StageSelector;

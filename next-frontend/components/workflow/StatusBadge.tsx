import { AlertTriangle, CheckCircle2, CircleDashed, RefreshCw, ShieldCheck } from "lucide-react";

import { statusLabel } from "../../lib/workflow";

export const statusIcon = (status: string, size = 14) => {
  if (status === "completed") return <CheckCircle2 size={size} />;
  if (status === "failed") return <AlertTriangle size={size} />;
  if (status === "running") return <RefreshCw className="spin-icon" size={size} />;
  if (status === "review_required" || status === "blocked") return <ShieldCheck size={size} />;
  return <CircleDashed size={size} />;
};

export function Badge({ status, children }: { status: string; children?: React.ReactNode }) {
  return (
    <span className={`badge ${status}`}>
      {statusIcon(status)}
      {children || statusLabel(status)}
    </span>
  );
}


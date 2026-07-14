import { RefreshCw, WifiOff } from "lucide-react";

export function PollingIndicator({
  isLive,
  warning,
  updatedAt
}: {
  isLive: boolean;
  warning: string | null;
  updatedAt?: string | null;
}) {
  if (warning) {
    return (
      <span className="badge warning">
        <WifiOff size={13} />
        Reconectando
      </span>
    );
  }

  if (isLive) {
    return (
      <span className="badge live">
        <RefreshCw className="spin-icon" size={13} />
        tempo real
      </span>
    );
  }

  return (
    <span className="badge muted">
      {updatedAt ? new Date(updatedAt).toLocaleTimeString("pt-BR") : "--:--"}
    </span>
  );
}

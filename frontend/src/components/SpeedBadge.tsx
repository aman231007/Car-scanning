import { cn } from "@/lib/utils";
import { formatKmh, speedStatus, type SpeedStatus } from "@/lib/speed";

const styles: Record<SpeedStatus, string> = {
  ok: "bg-success/15 text-success ring-success/30",
  warn: "bg-warning/15 text-warning ring-warning/30",
  over: "bg-primary/20 text-primary ring-primary/40",
};

const labels: Record<SpeedStatus, string> = {
  ok: "im Limit",
  warn: "leicht zu schnell",
  over: "zu schnell",
};

export function SpeedBadge({ kmh, limit, className }: { kmh: number; limit: number; className?: string }) {
  const status = speedStatus(kmh, limit);
  return (
    <span
      data-status={status}
      title={labels[status]}
      className={cn(
        "inline-flex items-baseline gap-1 rounded-full px-3 py-1 font-bold tabular-nums ring-1 ring-inset",
        styles[status],
        className,
      )}
    >
      <span className="text-lg leading-none">{formatKmh(kmh)}</span>
      <span className="text-xs font-medium opacity-80">km/h</span>
      <span className="sr-only">, {labels[status]}</span>
    </span>
  );
}

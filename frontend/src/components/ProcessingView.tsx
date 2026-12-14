import { Check, Loader2 } from "lucide-react";

import { STEPS } from "@/lib/blitzer-api";
import { cn } from "@/lib/utils";

type Props = {
  /** 0-100 */
  progress: number;
  /** index into STEPS */
  activeStep: number;
  etaText: string;
  fileName?: string | undefined;
};

export function ProcessingView({ progress, activeStep, etaText, fileName }: Props) {
  const percent = Math.round(Math.min(100, Math.max(0, progress)));
  return (
    <section className="animate-rise mx-auto max-w-2xl rounded-3xl border border-border bg-card p-6 sm:p-10">
      <div className="flex items-center gap-3 text-sm text-muted-foreground">
        <span className="relative flex size-3">
          <span className="animate-flash absolute inline-flex size-full rounded-full bg-primary" />
          <span className="relative inline-flex size-3 rounded-full bg-primary" />
        </span>
        <span className="min-w-0 truncate">{fileName ? `Auswertung läuft · ${fileName}` : "Auswertung läuft"}</span>
      </div>

      <div className="mt-6 flex items-end justify-between gap-4">
        <p className="text-6xl font-extrabold leading-none tracking-tight tabular-nums sm:text-7xl">
          {percent}
          <span className="ml-1 text-2xl font-semibold text-muted-foreground">%</span>
        </p>
        <p className="pb-1 text-right text-sm text-muted-foreground" data-testid="eta">
          {etaText}
        </p>
      </div>

      <div
        role="progressbar"
        aria-label="Fortschritt der Auswertung"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="relative mt-5 h-3 overflow-hidden rounded-full bg-secondary"
      >
        <div
          className="relative h-full overflow-hidden rounded-full bg-primary transition-[width] duration-700 ease-out"
          style={{ width: `${percent}%` }}
        >
          <span className="animate-sheen absolute inset-y-0 left-0 w-1/3 bg-linear-to-r from-transparent via-primary-foreground/40 to-transparent" />
        </div>
      </div>

      <ol className="mt-8 grid gap-3 sm:grid-cols-4">
        {STEPS.map((label, index) => {
          const state = index < activeStep ? "done" : index === activeStep ? "active" : "todo";
          return (
            <li
              key={label}
              aria-current={state === "active" ? "step" : undefined}
              className={cn(
                "flex items-center gap-3 rounded-xl border px-3 py-3 text-sm transition-colors sm:flex-col sm:items-start sm:gap-2",
                state === "active" && "border-primary/50 bg-primary/10 text-foreground",
                state === "done" && "border-border text-foreground",
                state === "todo" && "border-border text-muted-foreground",
              )}
            >
              <span
                className={cn(
                  "flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-bold",
                  state === "active" && "bg-primary text-primary-foreground",
                  state === "done" && "bg-success/20 text-success",
                  state === "todo" && "bg-secondary",
                )}
              >
                {state === "done" ? (
                  <Check className="size-4" aria-hidden="true" />
                ) : state === "active" ? (
                  <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                ) : (
                  index + 1
                )}
              </span>
              <span className="font-medium">{label}</span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}

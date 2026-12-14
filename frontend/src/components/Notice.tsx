import type { ReactNode } from "react";
import { AlertTriangle, PlugZap } from "lucide-react";

export function ErrorNotice({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div role="alert" className="animate-rise rounded-2xl border border-primary/40 bg-primary/10 p-5 sm:p-6">
      <div className="flex items-start gap-3">
        <AlertTriangle className="mt-0.5 size-5 shrink-0 text-primary" aria-hidden="true" />
        <div className="min-w-0">
          <p className="font-semibold">{title}</p>
          {children ? <div className="mt-1 text-sm text-muted-foreground">{children}</div> : null}
          {action ? <div className="mt-4">{action}</div> : null}
        </div>
      </div>
    </div>
  );
}

export function ApiMissingNotice() {
  return (
    <div role="status" className="rounded-2xl border border-warning/30 bg-warning/10 p-5">
      <div className="flex items-start gap-3">
        <PlugZap className="mt-0.5 size-5 shrink-0 text-warning" aria-hidden="true" />
        <div className="min-w-0">
          <p className="font-semibold">Die Blitzer-API ist noch nicht verbunden</p>
          <p className="mt-1 text-sm text-muted-foreground">
            Sobald die Adresse der API hinterlegt ist, kannst du hier Videos auswerten.
          </p>
        </div>
      </div>
    </div>
  );
}

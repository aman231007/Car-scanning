import { queryOptions, useSuspenseQuery } from "@tanstack/react-query";
import { Link, createFileRoute, useRouter, type ErrorComponentProps } from "@tanstack/react-router";
import { Camera, History } from "lucide-react";

import { ErrorNotice } from "@/components/Notice";
import { Button } from "@/components/ui/button";
import { listAnalyses } from "@/lib/history.functions";
import { formatDate, formatKmh } from "@/lib/speed";

const analysesQuery = queryOptions({
  queryKey: ["analyses"],
  queryFn: () => listAnalyses(),
});

export const Route = createFileRoute("/verlauf")({
  loader: ({ context }) => context.queryClient.ensureQueryData(analysesQuery),
  head: () => ({
    meta: [
      { title: "Verlauf – Blitzer" },
      { name: "description", content: "Alle früheren Auswertungen mit Datum, Blitzerfoto und Anzahl der Autos." },
      { property: "og:title", content: "Verlauf – Blitzer" },
      { property: "og:description", content: "Alle früheren Auswertungen mit Datum, Blitzerfoto und Anzahl der Autos." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
    ],
  }),
  component: HistoryPage,
  errorComponent: HistoryError,
  notFoundComponent: () => <ErrorNotice title="Der Verlauf wurde nicht gefunden." />,
});

function HistoryError({ reset }: ErrorComponentProps) {
  const router = useRouter();
  return (
    <ErrorNotice
      title="Der Verlauf konnte nicht geladen werden."
      action={
        <Button
          onClick={() => {
            void router.invalidate();
            reset();
          }}
        >
          Erneut versuchen
        </Button>
      }
    />
  );
}

function HistoryPage() {
  const { data } = useSuspenseQuery(analysesQuery);

  return (
    <div className="space-y-8">
      <div>
        <p className="text-sm font-semibold uppercase tracking-widest text-primary">Verlauf</p>
        <h1 className="mt-1 text-3xl font-extrabold tracking-tight sm:text-4xl">Frühere Auswertungen</h1>
      </div>

      {data.failed ? <ErrorNotice title="Der Verlauf konnte gerade nicht geladen werden." /> : null}

      {!data.failed && data.items.length === 0 ? (
        <div className="rounded-3xl border border-dashed border-input bg-card p-10 text-center">
          <History className="mx-auto size-10 text-muted-foreground" aria-hidden="true" />
          <p className="mt-4 text-lg font-semibold">Noch keine Auswertungen</p>
          <p className="mt-1 text-sm text-muted-foreground">Sobald ein Video fertig ausgewertet ist, erscheint es hier.</p>
          <Button asChild className="mt-6 rounded-xl">
            <Link to="/">Video auswerten</Link>
          </Button>
        </div>
      ) : null}

      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {data.items.map((item) => (
          <li key={item.id}>
            <Link
              to="/ergebnis/$id"
              params={{ id: item.jobId }}
              search={{ limit: item.speedLimit, ...(item.fileName ? { name: item.fileName } : {}) }}
              className="group block overflow-hidden rounded-2xl border border-border bg-card transition-all hover:-translate-y-0.5 hover:border-primary/60"
            >
              {item.thumbnailUrl ? (
                <img
                  src={item.thumbnailUrl}
                  alt={`Blitzerfoto aus ${item.fileName ?? "der Auswertung"}`}
                  loading="lazy"
                  width={480}
                  height={270}
                  className="aspect-video w-full bg-secondary object-cover"
                />
              ) : (
                <div className="flex aspect-video w-full items-center justify-center bg-secondary text-muted-foreground">
                  <Camera className="size-8" aria-hidden="true" />
                </div>
              )}
              <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-3 p-4">
                <div className="min-w-0">
                  <p className="truncate font-semibold">{item.fileName ?? "Auswertung"}</p>
                  <p className="text-sm text-muted-foreground">{formatDate(item.createdAt)}</p>
                  {item.maxKmh !== null ? (
                    <p className="mt-1 text-xs text-muted-foreground">
                      Schnellstes: {formatKmh(item.maxKmh)} km/h · Limit {item.speedLimit}
                    </p>
                  ) : null}
                </div>
                <p className="shrink-0 text-right">
                  <span className="block text-3xl font-extrabold leading-none tabular-nums">{item.carCount}</span>
                  <span className="text-xs text-muted-foreground">{item.carCount === 1 ? "Auto" : "Autos"}</span>
                </p>
              </div>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

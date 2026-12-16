import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, createFileRoute } from "@tanstack/react-router";
import { useServerFn } from "@tanstack/react-start";
import { useEffect, useRef, type ReactNode } from "react";
import { Camera, Car as CarIcon, Download, Gauge, Loader2, Play, TrendingUp, Zap } from "lucide-react";

import { BlitzVideo } from "@/components/BlitzVideo";
import { ApiMissingNotice, ErrorNotice } from "@/components/Notice";
import { SpeedBadge } from "@/components/SpeedBadge";
import { Button } from "@/components/ui/button";
import { errorText, getApiBase, getResult } from "@/lib/blitzer-api";
import { recordAnalysis } from "@/lib/history.functions";
import { DEFAULT_LIMIT_KMH, parseJobSearch } from "@/lib/job-search";
import { flashedCars, formatKmh, formatVideoTime, summarize } from "@/lib/speed";

export const Route = createFileRoute("/ergebnis/$id")({
  validateSearch: parseJobSearch,
  head: () => ({
    meta: [
      { title: "Ergebnis – Blitzer" },
      { name: "description", content: "Ergebnisvideo, Kennzahlen und gemessene km/h für jedes Auto." },
      { property: "og:title", content: "Ergebnis – Blitzer" },
      { property: "og:description", content: "Ergebnisvideo, Kennzahlen und gemessene km/h für jedes Auto." },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary" },
      { name: "robots", content: "noindex" },
    ],
  }),
  component: ResultPage,
});

function StatCard({ icon, label, value, unit, hint }: { icon: ReactNode; label: string; value: string; unit?: string; hint?: string }) {
  return (
    <div className="animate-rise rounded-2xl border border-border bg-card p-5">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        {icon}
        <span>{label}</span>
      </div>
      <p className="mt-3 text-4xl font-extrabold leading-none tracking-tight tabular-nums sm:text-5xl">
        {value}
        {unit ? <span className="ml-1.5 text-base font-semibold text-muted-foreground">{unit}</span> : null}
      </p>
      {hint ? <p className="mt-2 text-xs text-muted-foreground">{hint}</p> : null}
    </div>
  );
}

function ResultPage() {
  const { id } = Route.useParams();
  const search = Route.useSearch();
  const limit = search.limit ?? DEFAULT_LIMIT_KMH;
  const apiReady = getApiBase() !== null;
  const video = useRef<HTMLVideoElement>(null);
  const queryClient = useQueryClient();

  const result = useQuery({
    queryKey: ["result", id],
    queryFn: () => getResult(id),
    enabled: apiReady,
    retry: 1,
    staleTime: Infinity,
  });

  const record = useServerFn(recordAnalysis);
  const save = useMutation({
    mutationFn: record,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["analyses"] }),
  });
  const saved = useRef(false);
  const data = result.data;
  const fileName = search.name ?? null;
  useEffect(() => {
    if (!data || data.cars.length === 0 || saved.current) return;
    saved.current = true;
    const stats = summarize(data.cars, limit);
    const thumbnail = stats.fastest?.snapshotUrl ?? data.cars.find((car) => car.snapshotUrl)?.snapshotUrl ?? null;
    save.mutate({
      data: {
        jobId: id,
        fileName,
        speedLimit: limit,
        carCount: stats.count,
        maxKmh: stats.fastest ? Math.round(stats.fastest.kmh * 10) / 10 : null,
        thumbnailUrl: thumbnail,
      },
    });
  }, [data, id, limit, fileName, save]);

  const newVideo = (
    <Button asChild size="lg" className="rounded-xl">
      <Link to="/">Neues Video auswerten</Link>
    </Button>
  );

  if (!apiReady) return <div className="mx-auto max-w-2xl"><ApiMissingNotice /></div>;

  if (result.isPending) {
    return (
      <div className="flex items-center justify-center gap-3 py-24 text-muted-foreground">
        <Loader2 className="size-5 animate-spin" aria-hidden="true" /> Ergebnis wird geladen …
      </div>
    );
  }

  if (result.isError) {
    return (
      <div className="mx-auto max-w-2xl">
        <ErrorNotice title={errorText(result.error)} action={newVideo} />
      </div>
    );
  }

  const { cars, videoUrl } = result.data;
  const stats = summarize(cars, limit);
  const flashed = flashedCars(cars);

  function jumpTo(seconds: number) {
    const player = video.current;
    if (!player) return;
    player.currentTime = seconds;
    void player.play().catch(() => undefined);
    player.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  return (
    <div className="space-y-8">
      <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-4">
        <div className="min-w-0">
          <p className="text-sm font-semibold uppercase tracking-widest text-primary">Ergebnis</p>
          <h1 className="mt-1 truncate text-3xl font-extrabold tracking-tight sm:text-4xl">
            {search.name ?? "Deine Auswertung"}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">Tempolimit {limit} km/h</p>
        </div>
        <Button asChild variant="secondary" className="rounded-xl">
          <a href={videoUrl} download target="_blank" rel="noreferrer">
            <Download aria-hidden="true" /> <span className="hidden sm:inline">Video herunterladen</span>
            <span className="sm:hidden">Download</span>
          </a>
        </Button>
      </div>

      <BlitzVideo ref={video} src={videoUrl} cars={cars} />

      {flashed.length > 0 ? (
        <section className="animate-rise space-y-4">
          <h2 className="text-lg font-semibold">Geblitzt</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {flashed.map((car) => (
              <figure key={car.id} className="overflow-hidden rounded-2xl border border-red-600/50 bg-card">
                {car.snapshotUrl ? (
                  <a href={car.snapshotUrl} target="_blank" rel="noreferrer" className="block bg-black">
                    <img
                      src={car.snapshotUrl}
                      alt={`Blitzerfoto mit Kennzeichen von Auto #${car.id}`}
                      loading="lazy"
                      className="mx-auto max-h-[28rem] w-full object-contain"
                    />
                  </a>
                ) : null}
                <figcaption className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                  <span className="font-semibold tabular-nums">Auto #{car.id}</span>
                  <SpeedBadge kmh={car.kmh} limit={limit} />
                  <button
                    type="button"
                    onClick={() => jumpTo(Math.max(0, (car.overFromS ?? car.blitzS ?? 0) - 1))}
                    aria-label={`Im Video zur Überschreitung von Auto #${car.id} springen`}
                    className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-secondary px-3 py-1.5 text-sm font-medium tabular-nums transition-colors hover:bg-primary hover:text-primary-foreground"
                  >
                    <Play className="size-3.5" aria-hidden="true" /> {formatVideoTime(car.blitzS ?? 0)}
                  </button>
                </figcaption>
              </figure>
            ))}
          </div>
        </section>
      ) : null}

      {cars.length === 0 ? (
        <ErrorNotice title="Kein fahrendes Auto gefunden">
          In diesem Video wurde kein fahrendes Auto gemessen. Probiere ein Video, in dem Autos gut sichtbar vorbeifahren.
        </ErrorNotice>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-4">
            <StatCard icon={<CarIcon className="size-4" aria-hidden="true" />} label="Autos" value={String(stats.count)} />
            <StatCard
              icon={<Zap className="size-4 text-primary" aria-hidden="true" />}
              label="Schnellstes Auto"
              value={stats.fastest ? formatKmh(stats.fastest.kmh) : "–"}
              unit="km/h"
              {...(stats.fastest ? { hint: `Auto #${stats.fastest.id}` } : {})}
            />
            <StatCard
              icon={<TrendingUp className="size-4" aria-hidden="true" />}
              label="Durchschnitt"
              value={stats.average !== null ? formatKmh(stats.average) : "–"}
              unit="km/h"
            />
            <StatCard
              icon={<Gauge className="size-4" aria-hidden="true" />}
              label="Über dem Limit"
              value={String(stats.overLimit)}
              hint={`schneller als ${limit} km/h`}
            />
          </div>

          <section className="animate-rise overflow-hidden rounded-3xl border border-border bg-card">
            <h2 className="border-b border-border px-5 py-4 text-lg font-semibold">Alle Autos</h2>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="text-xs uppercase tracking-wider text-muted-foreground">
                  <tr>
                    <th scope="col" className="px-5 py-3 font-medium">Blitzerfoto</th>
                    <th scope="col" className="px-5 py-3 font-medium">ID</th>
                    <th scope="col" className="px-5 py-3 font-medium">Gemessen</th>
                    <th scope="col" className="px-5 py-3 font-medium">Zeitpunkt</th>
                  </tr>
                </thead>
                <tbody>
                  {cars.map((car) => (
                    <tr key={car.id} className="border-t border-border transition-colors hover:bg-accent/40">
                      <td className="px-5 py-3">
                        {car.snapshotUrl ? (
                          <a href={car.snapshotUrl} target="_blank" rel="noreferrer" className="block w-24 sm:w-32">
                            <img
                              src={car.snapshotUrl}
                              alt={`Blitzerfoto von Auto #${car.id}`}
                              loading="lazy"
                              width={128}
                              height={72}
                              className="aspect-video w-full rounded-lg bg-secondary object-cover"
                            />
                          </a>
                        ) : (
                          <span className="flex aspect-video w-24 items-center justify-center rounded-lg bg-secondary text-muted-foreground sm:w-32">
                            <Camera className="size-5" aria-hidden="true" />
                          </span>
                        )}
                      </td>
                      <td className="px-5 py-3 font-semibold tabular-nums">#{car.id}</td>
                      <td className="px-5 py-3">
                        <SpeedBadge kmh={car.kmh} limit={limit} />
                      </td>
                      <td className="px-5 py-3">
                        <button
                          type="button"
                          onClick={() => jumpTo(car.tSeconds)}
                          aria-label={`Im Video zu ${formatVideoTime(car.tSeconds)} springen`}
                          className="inline-flex cursor-pointer items-center gap-1.5 rounded-full bg-secondary px-3 py-1.5 font-medium tabular-nums transition-colors hover:bg-primary hover:text-primary-foreground"
                        >
                          <Play className="size-3.5" aria-hidden="true" /> {formatVideoTime(car.tSeconds)}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}

      <div className="flex justify-center">{newVideo}</div>
    </div>
  );
}

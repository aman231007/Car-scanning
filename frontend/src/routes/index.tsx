import { createFileRoute, useNavigate } from "@tanstack/react-router";
import { useRef, useState, type DragEvent } from "react";
import { ChevronDown, FileVideo, UploadCloud, X } from "lucide-react";

import { ApiMissingNotice, ErrorNotice } from "@/components/Notice";
import { ProcessingView } from "@/components/ProcessingView";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { MAX_VIDEO_BYTES, createJob, errorText, getApiBase } from "@/lib/blitzer-api";
import { DEFAULT_LIMIT_KMH } from "@/lib/job-search";
import { cn } from "@/lib/utils";

// The home route ships no og:image, so serve-time hosting can inject the
// project's social preview (explicit og:image or latest screenshot).
export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "Blitzer – Geschwindigkeit von Autos aus Videos messen" },
      {
        name: "description",
        content: "Video hochladen, Autos erkennen lassen und für jedes Auto die gemessenen km/h samt Blitzerfoto sehen.",
      },
      { property: "og:title", content: "Blitzer – Geschwindigkeit von Autos aus Videos messen" },
      {
        property: "og:description",
        content: "Video hochladen, Autos erkennen lassen und für jedes Auto die gemessenen km/h samt Blitzerfoto sehen.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: Index,
});

function checkVideo(file: File): string | null {
  const isVideo = /\.(mp4|mov)$/i.test(file.name) || file.type === "video/mp4" || file.type === "video/quicktime";
  if (!isVideo) return "Bitte wähle ein Video im Format mp4 oder mov.";
  if (file.size > MAX_VIDEO_BYTES) return "Das Video ist zu groß. Erlaubt sind höchstens 500 MB.";
  if (file.size === 0) return "Diese Datei ist leer.";
  return null;
}

function formatSize(bytes: number): string {
  return `${(bytes / (1024 * 1024)).toLocaleString("de-DE", { maximumFractionDigits: 1 })} MB`;
}

function Index() {
  const navigate = useNavigate();
  const fileInput = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragging, setDragging] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [limit, setLimit] = useState(String(DEFAULT_LIMIT_KMH));
  const [cameraHeight, setCameraHeight] = useState("");
  const [showPoints, setShowPoints] = useState(false);
  const [showStanding, setShowStanding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [upload, setUpload] = useState<number | null>(null);
  const apiReady = getApiBase() !== null;

  function pick(candidate: File | undefined) {
    if (!candidate) return;
    const problem = checkVideo(candidate);
    setError(problem);
    setFile(problem ? null : candidate);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    pick(event.dataTransfer.files[0]);
  }

  async function start() {
    if (!file) {
      setError("Bitte wähle zuerst ein Video aus.");
      return;
    }
    const limitValue = Number(limit.replace(",", "."));
    if (!Number.isFinite(limitValue) || limitValue < 1 || limitValue > 400) {
      setSettingsOpen(true);
      setError("Bitte gib ein Tempolimit zwischen 1 und 400 km/h ein.");
      return;
    }
    const heightText = cameraHeight.trim().replace(",", ".");
    const heightValue = heightText === "" ? null : Number(heightText);
    if (heightValue !== null && (!Number.isFinite(heightValue) || heightValue <= 0 || heightValue > 100)) {
      setSettingsOpen(true);
      setError("Bitte gib eine Kamerahöhe in Metern ein, zum Beispiel 1,6.");
      return;
    }
    setError(null);
    setUpload(0);
    try {
      const id = await createJob(
        { video: file, limit: Math.round(limitValue), cameraHeight: heightValue, showPoints, showStanding },
        setUpload,
      );
      await navigate({
        to: "/jobs/$id",
        params: { id },
        search: { limit: Math.round(limitValue), name: file.name },
      });
    } catch (problem) {
      setUpload(null);
      setError(errorText(problem));
    }
  }

  if (upload !== null) {
    return (
      <ProcessingView
        progress={upload}
        activeStep={0}
        etaText="Video wird hochgeladen …"
        fileName={file?.name}
      />
    );
  }

  return (
    <div className="mx-auto max-w-3xl">
      <div className="animate-rise">
        <p className="text-sm font-semibold uppercase tracking-widest text-primary">Geschwindigkeit messen</p>
        <h1 className="mt-2 text-4xl font-extrabold tracking-tight sm:text-5xl">Wie schnell war das Auto?</h1>
        <p className="mt-3 max-w-xl text-muted-foreground">
          Lade ein Video hoch. Blitzer erkennt jedes fahrende Auto, misst die km/h und macht ein Blitzerfoto.
        </p>
      </div>

      <div className="mt-8 space-y-4">
        {!apiReady ? <ApiMissingNotice /> : null}

        <div
          onDragOver={(event) => {
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          data-testid="dropzone"
          className={cn(
            "animate-rise rounded-3xl border-2 border-dashed bg-card p-8 text-center transition-all sm:p-12",
            dragging ? "scale-[1.01] border-primary bg-primary/10 shadow-glow" : "border-input hover:border-primary/60",
          )}
        >
          <input
            ref={fileInput}
            type="file"
            accept="video/mp4,video/quicktime,.mp4,.mov"
            className="sr-only"
            aria-label="Videodatei"
            onChange={(event) => {
              pick(event.target.files?.[0]);
              event.target.value = "";
            }}
          />
          {file ? (
            <div className="flex flex-col items-center gap-4">
              <span className="flex size-16 items-center justify-center rounded-2xl bg-success/15 text-success">
                <FileVideo className="size-8" aria-hidden="true" />
              </span>
              <div className="min-w-0 max-w-full">
                <p className="truncate text-lg font-semibold">{file.name}</p>
                <p className="text-sm text-muted-foreground">{formatSize(file.size)}</p>
              </div>
              <div className="flex flex-wrap justify-center gap-2">
                <Button variant="secondary" onClick={() => fileInput.current?.click()}>
                  Anderes Video wählen
                </Button>
                <Button variant="ghost" onClick={() => setFile(null)}>
                  <X aria-hidden="true" /> Entfernen
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-4">
              <span className="flex size-16 items-center justify-center rounded-2xl bg-primary/15 text-primary">
                <UploadCloud className="size-8" aria-hidden="true" />
              </span>
              <div>
                <p className="text-xl font-semibold sm:text-2xl">Video hier ablegen</p>
                <p className="mt-1 text-sm text-muted-foreground">mp4 oder mov, max. 500 MB</p>
              </div>
              <Button variant="secondary" size="lg" onClick={() => fileInput.current?.click()}>
                Datei wählen
              </Button>
            </div>
          )}
        </div>

        <Collapsible open={settingsOpen} onOpenChange={setSettingsOpen} className="rounded-2xl border border-border bg-card">
          <CollapsibleTrigger className="flex w-full items-center justify-between gap-3 rounded-2xl px-5 py-4 text-left font-medium">
            <span>
              Einstellungen <span className="text-sm font-normal text-muted-foreground">(optional)</span>
            </span>
            <ChevronDown
              className={cn("size-5 shrink-0 text-muted-foreground transition-transform", settingsOpen && "rotate-180")}
              aria-hidden="true"
            />
          </CollapsibleTrigger>
          <CollapsibleContent>
            <div className="grid gap-5 border-t border-border p-5 sm:grid-cols-2">
              <div className="space-y-2">
                <Label htmlFor="limit">Tempolimit in km/h</Label>
                <Input
                  id="limit"
                  inputMode="numeric"
                  value={limit}
                  onChange={(event) => setLimit(event.target.value)}
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="height">Kamerahöhe in m</Label>
                <Input
                  id="height"
                  inputMode="decimal"
                  placeholder="z. B. 1,6"
                  value={cameraHeight}
                  onChange={(event) => setCameraHeight(event.target.value)}
                />
              </div>
              <div className="flex items-center justify-between gap-4 rounded-xl bg-surface px-4 py-3">
                <Label htmlFor="points">Messpunkte anzeigen</Label>
                <Switch id="points" checked={showPoints} onCheckedChange={setShowPoints} />
              </div>
              <div className="flex items-center justify-between gap-4 rounded-xl bg-surface px-4 py-3">
                <Label htmlFor="standing">Stehende Autos anzeigen</Label>
                <Switch id="standing" checked={showStanding} onCheckedChange={setShowStanding} />
              </div>
            </div>
          </CollapsibleContent>
        </Collapsible>

        {error ? <ErrorNotice title={error} /> : null}

        <Button
          size="lg"
          className="h-14 w-full rounded-2xl text-base font-semibold shadow-glow"
          disabled={!apiReady}
          onClick={() => void start()}
        >
          Auswerten
        </Button>
      </div>
    </div>
  );
}

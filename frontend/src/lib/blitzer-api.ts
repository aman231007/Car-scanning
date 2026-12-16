import { z } from "zod";

import { DEFAULT_API_URL } from "./config";

export const MAX_VIDEO_BYTES = 500 * 1024 * 1024;

export const STEPS = [
  "Hochladen",
  "Autos erkennen",
  "Geschwindigkeit messen",
  "Video rendern",
] as const;

const jobSchema = z.object({
  status: z.enum(["queued", "running", "done", "error"]),
  progress: z.coerce.number().catch(0),
  step: z.string().nullish(),
  eta_s: z.number().nullish(),
  error: z.string().nullish(),
  message: z.string().nullish(),
  detail: z.string().nullish(),
});

const resultSchema = z.object({
  video_url: z.string(),
  cars: z
    .array(
      z.object({
        id: z.union([z.string(), z.number()]).transform(String),
        kmh: z.number(),
        t_s: z.number(),
        snapshot_url: z.string().nullish(),
        over_from_s: z.number().nullish(),
        over_to_s: z.number().nullish(),
        blitz_s: z.number().nullish(),
      }),
    )
    .default([]),
});

export type JobState = {
  status: "queued" | "running" | "done" | "error";
  progress: number;
  step: string | null;
  etaSeconds: number | null;
  errorText: string | null;
};
export type Car = {
  id: string;
  kmh: number;
  tSeconds: number;
  snapshotUrl: string | null;
  /** Stretch of the video (s) while the car is above the limit; null if it keeps the limit. */
  overFromS: number | null;
  overToS: number | null;
  /** Moment of the Blitzerfoto (s); null if the car was not flashed. */
  blitzS: number | null;
};
export type JobResult = { videoUrl: string; cars: Car[] };

export class BlitzerError extends Error {}

export function getApiBase(): string | null {
  const fromEnv: unknown = import.meta.env["VITE_API_URL"];
  const raw = typeof fromEnv === "string" && fromEnv.trim() !== "" ? fromEnv : DEFAULT_API_URL;
  const base = raw.trim().replace(/\/+$/, "");
  return base === "" ? null : base;
}

function requireBase(): string {
  const base = getApiBase();
  if (base === null) throw new BlitzerError("Die Blitzer-API ist noch nicht verbunden.");
  return base;
}

/** The API may answer with paths like /files/x.mp4; make them absolute. */
function absoluteUrl(url: string, base: string): string {
  try {
    return new URL(url, `${base}/`).toString();
  } catch {
    return url;
  }
}

const NO_CAR =
  /no (moving |driving )?(car|vehicle)|kein(e|en)? .*(auto|fahrzeug)|no speeds measured/i;

/** Turns whatever the API said into a sentence a visitor understands. */
export function friendlyMessage(raw: string | null | undefined, status?: number): string {
  if (raw && NO_CAR.test(raw)) {
    return "Kein fahrendes Auto gefunden. Probiere ein Video, in dem Autos gut sichtbar vorbeifahren.";
  }
  if (status === 413) return "Das Video ist zu groß. Erlaubt sind höchstens 500 MB.";
  if (status === 415 || status === 422 || status === 400) {
    return "Dieses Video konnte nicht gelesen werden. Bitte lade eine mp4- oder mov-Datei hoch.";
  }
  if (status === 404) return "Diese Auswertung wurde nicht gefunden.";
  if (status !== undefined && status >= 500) {
    return "Bei der Auswertung ist etwas schiefgelaufen. Bitte versuche es gleich noch einmal.";
  }
  return "Die Auswertung hat nicht geklappt. Bitte versuche es noch einmal.";
}

const UNREACHABLE =
  "Die Blitzer-API ist gerade nicht erreichbar. Bitte versuche es gleich noch einmal.";

export function errorText(error: unknown): string {
  return error instanceof BlitzerError ? error.message : UNREACHABLE;
}

function detailFrom(body: unknown): string | null {
  if (body === null || typeof body !== "object") return null;
  const record = body as Record<string, unknown>;
  for (const key of ["detail", "message", "error"]) {
    const value = record[key];
    if (typeof value === "string") return value;
  }
  return null;
}

async function getJson(path: string): Promise<unknown> {
  const base = requireBase();
  let response: Response;
  try {
    response = await fetch(`${base}${path}`, { headers: { Accept: "application/json" } });
  } catch {
    throw new BlitzerError(UNREACHABLE);
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new BlitzerError(friendlyMessage(detailFrom(body), response.status));
  return body;
}

export async function getJob(id: string): Promise<JobState> {
  const parsed = jobSchema.safeParse(await getJson(`/api/jobs/${encodeURIComponent(id)}`));
  if (!parsed.success) throw new BlitzerError(friendlyMessage(null));
  const job = parsed.data;
  return {
    status: job.status,
    progress: Math.min(100, Math.max(0, job.progress)),
    step: job.step ?? null,
    etaSeconds: job.eta_s ?? null,
    errorText:
      job.status === "error"
        ? friendlyMessage(job.error ?? job.message ?? job.detail ?? job.step)
        : null,
  };
}

export async function getResult(id: string): Promise<JobResult> {
  const base = requireBase();
  const parsed = resultSchema.safeParse(
    await getJson(`/api/jobs/${encodeURIComponent(id)}/result`),
  );
  if (!parsed.success) throw new BlitzerError(friendlyMessage(null));
  return {
    videoUrl: absoluteUrl(parsed.data.video_url, base),
    cars: parsed.data.cars.map((car) => ({
      id: car.id,
      kmh: car.kmh,
      tSeconds: car.t_s,
      snapshotUrl: car.snapshot_url ? absoluteUrl(car.snapshot_url, base) : null,
      overFromS: car.over_from_s ?? null,
      overToS: car.over_to_s ?? null,
      blitzS: car.blitz_s ?? null,
    })),
  };
}

export type NewJob = {
  video: File;
  limit: number;
  cameraHeight: number | null;
  showPoints: boolean;
  showStanding: boolean;
};

/** Uploads the video; onProgress gets 0-100 while the file is sent. */
export function createJob(job: NewJob, onProgress: (percent: number) => void): Promise<string> {
  return new Promise((resolve, reject) => {
    let base: string;
    try {
      base = requireBase();
    } catch (error) {
      reject(error instanceof Error ? error : new BlitzerError(UNREACHABLE));
      return;
    }
    const form = new FormData();
    form.append("video", job.video);
    form.append("limit", String(job.limit));
    form.append("show_points", String(job.showPoints));
    form.append("show_standing", String(job.showStanding));
    if (job.cameraHeight !== null) form.append("camera_height", String(job.cameraHeight));

    const request = new XMLHttpRequest();
    request.open("POST", `${base}/api/jobs`);
    request.responseType = "text";
    request.upload.onprogress = (event) => {
      if (event.lengthComputable && event.total > 0) onProgress((event.loaded / event.total) * 100);
    };
    request.onerror = () => reject(new BlitzerError(UNREACHABLE));
    request.onabort = () => reject(new BlitzerError("Der Upload wurde abgebrochen."));
    request.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(request.responseText);
      } catch {
        body = null;
      }
      if (request.status < 200 || request.status >= 300) {
        reject(new BlitzerError(friendlyMessage(detailFrom(body), request.status)));
        return;
      }
      const id =
        body !== null && typeof body === "object" ? (body as Record<string, unknown>)["id"] : null;
      if (typeof id === "string" || typeof id === "number") resolve(String(id));
      else reject(new BlitzerError(friendlyMessage(null)));
    };
    request.send(form);
  });
}

/** Which of the four steps is active, from the API's step text or the progress. */
export function stepIndex(job: Pick<JobState, "status" | "step" | "progress">): number {
  if (job.status === "queued") return 0;
  const step = (job.step ?? "").toLowerCase();
  if (/render|video|schreib|encod/.test(step)) return 3;
  if (/speed|mess|geschwind|kmh|km\/h/.test(step)) return 2;
  if (/detect|erkenn|track|yolo/.test(step)) return 1;
  if (/upload|hochlad|queue/.test(step)) return 0;
  if (job.progress >= 85) return 3;
  if (job.progress >= 55) return 2;
  return 1;
}

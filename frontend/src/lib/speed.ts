export type SpeedStatus = "ok" | "warn" | "over";

/** Cars up to this many km/h above the limit are yellow, anything faster is red. */
export const YELLOW_TOLERANCE_KMH = 10;

export function speedStatus(kmh: number, limit: number): SpeedStatus {
  if (kmh <= limit) return "ok";
  if (kmh <= limit + YELLOW_TOLERANCE_KMH) return "warn";
  return "over";
}

export type MeasuredCar = { id: string; kmh: number };

export function summarize<T extends MeasuredCar>(cars: T[], limit: number) {
  let fastest: T | null = null;
  let sum = 0;
  let overLimit = 0;
  for (const car of cars) {
    if (fastest === null || car.kmh > fastest.kmh) fastest = car;
    sum += car.kmh;
    if (car.kmh > limit) overLimit += 1;
  }
  return {
    count: cars.length,
    fastest,
    average: cars.length > 0 ? sum / cars.length : null,
    overLimit,
  };
}

export type TimedCar = { overFromS: number | null; overToS: number | null; blitzS: number | null };

/** Slack around the stretch above the limit, since only every 2nd frame is measured. */
export const OVER_TOLERANCE_S = 0.15;
/** A bigger jump in playback time is a seek, which never fires the flash. */
export const MAX_PLAYBACK_STEP_S = 0.6;

/** True while any car in the video is above the limit at time t (s). */
export function isOverAt(cars: TimedCar[], t: number): boolean {
  return cars.some(
    (car) =>
      car.overFromS !== null &&
      car.overToS !== null &&
      t >= car.overFromS - OVER_TOLERANCE_S &&
      t <= car.overToS + OVER_TOLERANCE_S,
  );
}

/** Cars whose Blitzerfoto moment was passed while playing from prevT to t. */
export function blitzesCrossed<T extends TimedCar>(cars: T[], prevT: number, t: number): T[] {
  const step = t - prevT;
  if (step <= 0 || step >= MAX_PLAYBACK_STEP_S) return [];
  return cars.filter((car) => car.blitzS !== null && car.blitzS > prevT && car.blitzS <= t);
}

/** Cars that got a Blitzerfoto, in video order. */
export function flashedCars<T extends TimedCar>(cars: T[]): T[] {
  return cars
    .filter((car) => car.blitzS !== null)
    .sort((a, b) => (a.blitzS ?? 0) - (b.blitzS ?? 0));
}

export function formatKmh(kmh: number): string {
  return String(Math.round(kmh));
}

/** Position in the video as m:ss. */
export function formatVideoTime(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

export function formatEta(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0)
    return "Restzeit wird berechnet …";
  const total = Math.round(seconds);
  if (total < 5) return "Gleich fertig";
  if (total < 60) return `Noch ca. ${total} s`;
  const minutes = Math.floor(total / 60);
  const rest = total % 60;
  return rest === 0 ? `Noch ca. ${minutes} min` : `Noch ca. ${minutes} min ${rest} s`;
}

const dateFormat = new Intl.DateTimeFormat("de-DE", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "Europe/Berlin",
});

export function formatDate(iso: string): string {
  return dateFormat.format(new Date(iso));
}

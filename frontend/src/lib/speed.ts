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

export function formatKmh(kmh: number): string {
  return String(Math.round(kmh));
}

/** Position in the video as m:ss. */
export function formatVideoTime(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, "0")}`;
}

export function formatEta(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds) || seconds < 0) return "Restzeit wird berechnet …";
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

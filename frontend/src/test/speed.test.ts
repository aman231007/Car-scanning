import { describe, expect, it } from "vitest";

import { blitzesCrossed, flashedCars, isOverAt, speedStatus, summarize } from "@/lib/speed";

describe("Tempo-Status", () => {
  it("ist grün bis zum Limit", () => {
    expect(speedStatus(50, 50)).toBe("ok");
    expect(speedStatus(32, 50)).toBe("ok");
  });

  it("ist gelb bis 10 km/h über dem Limit", () => {
    expect(speedStatus(50.1, 50)).toBe("warn");
    expect(speedStatus(60, 50)).toBe("warn");
  });

  it("ist rot ab mehr als 10 km/h über dem Limit", () => {
    expect(speedStatus(60.1, 50)).toBe("over");
  });
});

describe("Kennzahlen", () => {
  it("zählt Autos, schnellstes Auto, Durchschnitt und Autos über dem Limit", () => {
    const cars = [
      { id: "1", kmh: 33 },
      { id: "2", kmh: 52 },
      { id: "3", kmh: 71 },
    ];
    const stats = summarize(cars, 50);
    expect(stats.count).toBe(3);
    expect(stats.fastest?.id).toBe("3");
    expect(stats.average).toBe(52);
    expect(stats.overLimit).toBe(2);
  });

  it("liefert ohne Autos keinen Durchschnitt", () => {
    expect(summarize([], 50)).toEqual({ count: 0, fastest: null, average: null, overLimit: 0 });
  });
});

describe("Blitzer im Video", () => {
  const fast = { id: "1", overFromS: 2, overToS: 4, blitzS: 3.5 };
  const slow = { id: "2", overFromS: null, overToS: null, blitzS: null };

  it("ist rot, solange ein Auto über dem Limit fährt", () => {
    expect(isOverAt([fast, slow], 1)).toBe(false);
    expect(isOverAt([fast, slow], 1.9)).toBe(true);
    expect(isOverAt([fast, slow], 3)).toBe(true);
    expect(isOverAt([fast, slow], 4.1)).toBe(true);
    expect(isOverAt([fast, slow], 4.5)).toBe(false);
    expect(isOverAt([slow], 3)).toBe(false);
  });

  it("blitzt beim normalen Abspielen über den Blitzmoment", () => {
    expect(blitzesCrossed([fast, slow], 3.4, 3.5)).toEqual([fast]);
    expect(blitzesCrossed([fast, slow], 3.5, 3.6)).toEqual([]);
    expect(blitzesCrossed([fast, slow], 3.0, 3.3)).toEqual([]);
  });

  it("blitzt nicht beim Springen oder Zurückspulen", () => {
    expect(blitzesCrossed([fast], 1, 5)).toEqual([]);
    expect(blitzesCrossed([fast], 3.6, 3.4)).toEqual([]);
  });

  it("listet nur geblitzte Autos in Videoreihenfolge", () => {
    const early = { id: "3", overFromS: 0, overToS: 1, blitzS: 0.5 };
    expect(flashedCars([fast, slow, early]).map((car) => car.id)).toEqual(["3", "1"]);
  });
});

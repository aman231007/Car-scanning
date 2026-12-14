import { describe, expect, it } from "vitest";

import { speedStatus, summarize } from "@/lib/speed";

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

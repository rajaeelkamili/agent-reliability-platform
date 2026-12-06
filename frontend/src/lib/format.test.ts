import { describe, expect, it, vi } from "vitest";

import {
  durationMs,
  fmtCompact,
  fmtDate,
  fmtMoney,
  fmtMs,
  fmtNumber,
  fmtPct,
  relTime,
  shortId,
} from "./format";

describe("number formatting", () => {
  it("groups large numbers and honours digits", () => {
    expect(fmtNumber(1234.567, 2)).toBe(
      (1234.567).toLocaleString(undefined, {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      }),
    );
  });

  it("treats null, undefined and NaN as missing", () => {
    expect(fmtNumber(null)).toBe("—");
    expect(fmtNumber(undefined)).toBe("—");
    expect(fmtNumber(Number.NaN)).toBe("—");
    expect(fmtMoney(null)).toBe("—");
    expect(fmtPct(undefined)).toBe("—");
    expect(fmtMs(Number.NaN)).toBe("—");
    expect(fmtCompact(null)).toBe("—");
  });

  it("formats money with cents for large amounts and fixed digits for small ones", () => {
    expect(fmtMoney(0.001234)).toBe("$0.0012");
    expect(fmtMoney(1234.5)).toMatch(/^\$1,?234\.5$/);
  });

  it("formats percentages from ratios", () => {
    expect(fmtPct(0.1234, 1)).toBe("12.3%");
    expect(fmtPct(1)).toBe("100.0%");
  });

  it("formats milliseconds with a human scale", () => {
    expect(fmtMs(5)).toBe("5.00 ms");
    expect(fmtMs(42.4)).toBe("42 ms");
    expect(fmtMs(1500)).toBe("1.50 s");
  });

  it("compacts large counts", () => {
    expect(fmtCompact(1500)).toBe("1.5K");
  });
});

describe("dates and durations", () => {
  it("returns a placeholder for missing or invalid dates", () => {
    expect(fmtDate(null)).toBe("—");
    expect(fmtDate("not-a-date")).toBe("—");
    expect(relTime(undefined)).toBe("—");
    expect(relTime("not-a-date")).toBe("—");
  });

  it("renders relative time from the current clock", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-01-01T12:00:00Z"));
    expect(relTime("2026-01-01T11:55:00Z")).toMatch(/5 minutes? ago/);
    expect(relTime("2026-01-01T12:30:00Z")).toMatch(/in 30 minutes/);
    vi.useRealTimers();
  });

  it("clamps negative durations and ignores incomplete pairs", () => {
    expect(durationMs("2026-01-01T00:00:00Z", "2026-01-01T00:00:01.250Z")).toBe(1250);
    expect(durationMs("2026-01-01T00:00:02Z", "2026-01-01T00:00:01Z")).toBe(0);
    expect(durationMs(null, "2026-01-01T00:00:01Z")).toBeNull();
    expect(durationMs("bad", "2026-01-01T00:00:01Z")).toBeNull();
  });
});

describe("shortId", () => {
  it("truncates identifiers and handles missing values", () => {
    expect(shortId("1234567890", 4)).toBe("1234");
    expect(shortId("abc")).toBe("abc");
    expect(shortId(null)).toBe("—");
  });
});

import { describe, expect, it } from "vitest";
import { formatClock, hasTimer, remainingSeconds } from "./timer";

describe("remainingSeconds", () => {
  it("counts down to the end of a running timer", () => {
    expect(remainingSeconds("2026-11-28T12:10:00Z", null, Date.parse("2026-11-28T12:00:00Z"))).toBe(600);
  });

  it("rounds down, also below zero", () => {
    expect(remainingSeconds("2026-11-28T12:00:00Z", null, Date.parse("2026-11-28T12:01:05.200Z"))).toBe(-66);
  });

  it("returns the frozen rest of a paused timer", () => {
    expect(remainingSeconds(null, -125, 0)).toBe(-125);
  });

  it("returns null without a timer", () => {
    expect(remainingSeconds(null, null, 0)).toBeNull();
  });
});

describe("formatClock", () => {
  it("formats minutes without a leading zero", () => {
    expect(formatClock(600)).toBe("10:00");
    expect(formatClock(5)).toBe("0:05");
  });

  it("puts a minus in front below zero", () => {
    expect(formatClock(-125)).toBe("-2:05");
  });
});

describe("hasTimer", () => {
  it("is true for a running and for a paused timer", () => {
    expect(hasTimer({ timer_ends_at: "2026-11-28T12:10:00Z", timer_paused_remaining: null })).toBe(true);
    expect(hasTimer({ timer_ends_at: null, timer_paused_remaining: -125 })).toBe(true);
    expect(hasTimer({ timer_ends_at: null, timer_paused_remaining: 0 })).toBe(true);
  });

  it("is false without a timer", () => {
    expect(hasTimer({ timer_ends_at: null, timer_paused_remaining: null })).toBe(false);
  });
});

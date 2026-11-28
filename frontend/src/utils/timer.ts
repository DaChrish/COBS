import type { Pod } from "../api/types";

/**
 * Seconds left on a pod timer at `now` (ms): the frozen rest of a paused
 * timer, else the time to its end, rounded down. Negative once it ran out;
 * null without a timer.
 */
export function remainingSeconds(endsAt: string | null, pausedRemaining: number | null, now: number): number | null {
  if (pausedRemaining !== null) return pausedRemaining;
  if (endsAt) return Math.floor((Date.parse(endsAt) - now) / 1000);
  return null;
}

/** "m:ss", with a minus in front below zero; minutes without a leading zero. */
export function formatClock(seconds: number): string {
  const abs = Math.abs(seconds);
  const minutes = Math.floor(abs / 60);
  const rest = abs % 60;
  return `${seconds < 0 ? "-" : ""}${minutes}:${rest.toString().padStart(2, "0")}`;
}

/** A pod has a timer while it runs and while it is paused. */
export function hasTimer(pod: Pick<Pod, "timer_ends_at" | "timer_paused_remaining">): boolean {
  return pod.timer_ends_at !== null || pod.timer_paused_remaining !== null;
}

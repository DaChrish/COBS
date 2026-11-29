import type { DraftPhotoStatus, Match } from "../../api/types";

/** The highest swiss round among the matches; 0 without matches. */
export function lastRound(matches: Match[]): number {
  return matches.reduce((max, m) => Math.max(max, m.swiss_round), 0);
}

/**
 * Non-bye matches with a final result or at least one player's report: the
 * results a reset would throw away. Same rule as `count_reported` in
 * backend/cobs/logic/points.py.
 */
export function countReported(matches: Match[]): number {
  return matches.filter((m) =>
    !m.is_bye && (
      m.reported
      || m.p1_reported_p1_wins !== null
      || m.p1_reported_p2_wins !== null
      || m.p2_reported_p1_wins !== null
      || m.p2_reported_p2_wins !== null
    )
  ).length;
}

/** All POOL, DECK and RETURNED photos of a draft; 0 while its status is unknown. */
export function countPhotos(status: DraftPhotoStatus | undefined): number {
  return (status?.players ?? []).reduce(
    (sum, p) => sum + p.pool.length + p.deck.length + p.returned.length,
    0,
  );
}

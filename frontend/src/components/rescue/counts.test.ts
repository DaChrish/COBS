import { describe, expect, it } from "vitest";
import type { DraftPhotoStatus, Match, PhotoItem, PlayerPhotoStatus } from "../../api/types";
import { countPhotos, countReported, lastRound } from "./counts";

function match(overrides: Partial<Match> = {}): Match {
  return {
    id: "m", pod_id: "p1", swiss_round: 1, table_number: 1,
    player1_id: "a", player1_username: "A", player2_id: "b", player2_username: "B",
    player1_wins: 0, player2_wins: 0, is_bye: false, reported: false, has_conflict: false, editable: true,
    p1_reported_p1_wins: null, p1_reported_p2_wins: null, p2_reported_p1_wins: null, p2_reported_p2_wins: null,
    ...overrides,
  };
}

function player(pool: number, deck: number, returned: number): PlayerPhotoStatus {
  const items = (n: number) => Array.from({ length: n }, (_, i) => ({ id: `x${i}` }) as unknown as PhotoItem);
  return {
    tournament_player_id: "tp", user_id: "u", username: "U",
    pool: items(pool), deck: items(deck), returned: items(returned),
  };
}

describe("lastRound", () => {
  it("is 0 without matches", () => {
    expect(lastRound([])).toBe(0);
  });

  it("is the highest swiss round", () => {
    expect(lastRound([match({ swiss_round: 1 }), match({ swiss_round: 3 }), match({ swiss_round: 2 })])).toBe(3);
  });
});

describe("countReported", () => {
  it("counts final results and partial reports, not byes", () => {
    const reported = match({ reported: true, player1_wins: 2 });
    const partialP2 = match({ p2_reported_p1_wins: 1, p2_reported_p2_wins: 2 });
    const open = match();
    const reportedBye = match({ is_bye: true, reported: true, player2_id: null, player2_username: null });

    expect(countReported([reported, partialP2, open, reportedBye])).toBe(2);
  });
});

describe("countPhotos", () => {
  it("sums pool, deck and returned photos of all players", () => {
    const status: DraftPhotoStatus = { total_players: 2, pool_deck_ready: 1, returned_ready: 1, players: [] };

    expect(countPhotos({ ...status, players: [player(1, 2, 0), player(0, 0, 1)] })).toBe(4);
  });

  it("is 0 without a status", () => {
    expect(countPhotos(undefined)).toBe(0);
  });
});

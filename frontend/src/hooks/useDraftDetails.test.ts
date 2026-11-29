import { act, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../api/client";
import type { Draft, DraftPhotoStatus, Match } from "../api/types";
import de from "../i18n/de.json";
import { notifyError } from "../utils/notify";
import { renderHookWithProviders } from "../test/render";
import { useDraftDetails } from "./useDraftDetails";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));

const mockFetch = vi.mocked(apiFetch);
const mockNotifyError = vi.mocked(notifyError);

function draft(id: string, round: number): Draft {
  return { id, round_number: round, status: "ACTIVE", pods: [] };
}

function photoStatus(ready: number): DraftPhotoStatus {
  return { total_players: 8, pool_deck_ready: ready, returned_ready: 0, players: [] };
}

function match(id: string): Match {
  return { id } as unknown as Match;
}

/** Answers like the server; `ready` and `matchId` are what the next answers contain. */
let ready = 1;
let matchId = "m1";
function serve() {
  mockFetch.mockImplementation(async (path: string) => {
    const m = path.match(/\/drafts\/([^/]+)\/(photos\/status|matches)$/);
    if (!m) throw new Error(`unexpected path ${path}`);
    return (m[2] === "matches" ? [match(`${m[1]}-${matchId}`)] : photoStatus(ready)) as never;
  });
}

function setup(initial: Draft[] | null) {
  const refetchDrafts = vi.fn();
  const hook = renderHookWithProviders(
    ({ drafts }: { drafts: Draft[] | null }) => useDraftDetails("t1", drafts, refetchDrafts),
    { initialProps: { drafts: initial } },
  );
  return { ...hook, refetchDrafts };
}

function paths() {
  return mockFetch.mock.calls.map((c) => c[0]);
}

beforeEach(() => {
  mockFetch.mockReset();
  mockNotifyError.mockReset();
  ready = 1;
  matchId = "m1";
  serve();
});

describe("useDraftDetails", () => {
  it("loads details once per draft and not again when the drafts array is re-created with the same ids", async () => {
    const { result, rerender } = setup([draft("d1", 1), draft("d2", 2)]);
    await waitFor(() => expect(result.current.matchesByDraft.d2).toBeDefined());
    expect(paths().sort()).toEqual([
      "/tournaments/t1/drafts/d1/matches",
      "/tournaments/t1/drafts/d1/photos/status",
      "/tournaments/t1/drafts/d2/matches",
      "/tournaments/t1/drafts/d2/photos/status",
    ]);
    expect(result.current.photoStatus.d1.pool_deck_ready).toBe(1);

    // A refetch of the draft list yields new objects with the same ids.
    rerender({ drafts: [draft("d1", 1), draft("d2", 2)] });
    await act(async () => {});

    expect(mockFetch).toHaveBeenCalledTimes(4);
  });

  it("loads details for a newly added draft only", async () => {
    const { result, rerender } = setup([draft("d1", 1)]);
    await waitFor(() => expect(result.current.matchesByDraft.d1).toBeDefined());
    mockFetch.mockClear();

    rerender({ drafts: [draft("d1", 1), draft("d2", 2)] });
    await waitFor(() => expect(result.current.matchesByDraft.d2).toBeDefined());

    expect(paths().sort()).toEqual([
      "/tournaments/t1/drafts/d2/matches",
      "/tournaments/t1/drafts/d2/photos/status",
    ]);
  });

  it("match_reported reloads only the affected draft", async () => {
    const { result, refetchDrafts } = setup([draft("d1", 1), draft("d2", 2)]);
    await waitFor(() => expect(result.current.matchesByDraft.d2).toBeDefined());
    mockFetch.mockClear();
    matchId = "m2";

    await act(async () => {
      result.current.handleEvent({ event: "match_reported", data: { match_id: "x", draft_id: "d2" } });
    });

    expect(paths().sort()).toEqual([
      "/tournaments/t1/drafts/d2/matches",
      "/tournaments/t1/drafts/d2/photos/status",
    ]);
    expect(refetchDrafts).not.toHaveBeenCalled();
    expect(result.current.matchesByDraft.d2[0].id).toBe("d2-m2");
    expect(result.current.matchesByDraft.d1[0].id).toBe("d1-m1");
  });

  it("pairings_ready reloads the affected draft and the draft list", async () => {
    const { result, refetchDrafts } = setup([draft("d1", 1), draft("d2", 2)]);
    await waitFor(() => expect(result.current.matchesByDraft.d2).toBeDefined());
    mockFetch.mockClear();

    await act(async () => {
      result.current.handleEvent({ event: "pairings_ready", data: { draft_id: "d1" } });
    });

    expect(paths().sort()).toEqual([
      "/tournaments/t1/drafts/d1/matches",
      "/tournaments/t1/drafts/d1/photos/status",
    ]);
    expect(refetchDrafts).toHaveBeenCalledTimes(1);
  });

  it("timer_update refetches the draft list without reloading details", async () => {
    const { result, refetchDrafts } = setup([draft("d1", 1)]);
    await waitFor(() => expect(result.current.matchesByDraft.d1).toBeDefined());
    mockFetch.mockClear();

    for (const event of ["timer_update", "draft_created", "status_changed"]) {
      await act(async () => {
        result.current.handleEvent({ event, data: {} });
      });
    }

    expect(refetchDrafts).toHaveBeenCalledTimes(3);
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("reconnected reloads everything", async () => {
    const { result, refetchDrafts } = setup([draft("d1", 1), draft("d2", 2)]);
    await waitFor(() => expect(result.current.matchesByDraft.d2).toBeDefined());
    mockFetch.mockClear();

    await act(async () => {
      result.current.handleEvent({ event: "reconnected", data: {} });
    });

    expect(refetchDrafts).toHaveBeenCalledTimes(1);
    expect(paths().sort()).toEqual([
      "/tournaments/t1/drafts/d1/matches",
      "/tournaments/t1/drafts/d1/photos/status",
      "/tournaments/t1/drafts/d2/matches",
      "/tournaments/t1/drafts/d2/photos/status",
    ]);
  });

  it("reloads the affected draft on round_reset and pod_changed", async () => {
    const { result, refetchDrafts } = setup([draft("d1", 1), draft("d2", 2)]);
    await waitFor(() => expect(result.current.matchesByDraft.d2).toBeDefined());

    for (const event of ["round_reset", "pod_changed"]) {
      mockFetch.mockClear();
      refetchDrafts.mockClear();
      await act(async () => {
        result.current.handleEvent({ event, data: { draft_id: "d2", pod_id: "p1" } });
      });

      expect(paths().sort()).toEqual([
        "/tournaments/t1/drafts/d2/matches",
        "/tournaments/t1/drafts/d2/photos/status",
      ]);
      expect(refetchDrafts).toHaveBeenCalledTimes(1);
    }
  });

  it("drops the deleted draft and reloads the reactivated one on draft_reset", async () => {
    const { result, refetchDrafts } = setup([draft("d1", 1), draft("d2", 2)]);
    await waitFor(() => expect(result.current.matchesByDraft.d2).toBeDefined());
    mockFetch.mockClear();

    await act(async () => {
      result.current.handleEvent({ event: "draft_reset", data: { draft_id: "d2" } });
    });

    expect(result.current.matchesByDraft.d2).toBeUndefined();
    expect(result.current.photoStatus.d2).toBeUndefined();
    expect(result.current.matchesByDraft.d1).toBeDefined();
    expect(refetchDrafts).toHaveBeenCalledTimes(1);
    expect(paths().sort()).toEqual([
      "/tournaments/t1/drafts/d1/matches",
      "/tournaments/t1/drafts/d1/photos/status",
    ]);
  });

  it("forgetDraft drops a draft's details and names the reactivated draft", async () => {
    const { result } = setup([draft("d1", 1), draft("d2", 2)]);
    await waitFor(() => expect(result.current.matchesByDraft.d2).toBeDefined());

    let next: string | null = null;
    await act(async () => {
      next = result.current.forgetDraft("d2");
    });

    expect(next).toBe("d1");
    expect(result.current.matchesByDraft.d2).toBeUndefined();
    expect(result.current.photoStatus.d2).toBeUndefined();
  });

  it("an event for an unknown draft id falls back to reloading the draft list", async () => {
    const { result, refetchDrafts } = setup([draft("d1", 1)]);
    await waitFor(() => expect(result.current.matchesByDraft.d1).toBeDefined());
    mockFetch.mockClear();

    await act(async () => {
      result.current.handleEvent({ event: "match_reported", data: { match_id: "x", draft_id: "d9" } });
    });
    await act(async () => {
      result.current.handleEvent({ event: "match_reported", data: {} });
    });

    expect(refetchDrafts).toHaveBeenCalledTimes(2);
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("keeps the last data and notifies once when reloading keeps failing", async () => {
    const { result } = setup([draft("d1", 1)]);
    await waitFor(() => expect(result.current.matchesByDraft.d1).toBeDefined());
    mockFetch.mockRejectedValue(new ApiError(503, null));

    for (let i = 0; i < 3; i++) {
      await act(async () => {
        result.current.handleEvent({ event: "match_reported", data: { match_id: "x", draft_id: "d1" } });
      });
    }

    expect(mockFetch).toHaveBeenCalledTimes(2 + 6);
    expect(result.current.matchesByDraft.d1[0].id).toBe("d1-m1");
    expect(result.current.photoStatus.d1.pool_deck_ready).toBe(1);
    expect(mockNotifyError).toHaveBeenCalledTimes(1);
    expect(mockNotifyError.mock.calls[0][0])
      .toBe(`${de.adminTournament.draftDetailsLoadFailed}: ${de.errors.serverUnavailable}`);

    // After a successful reload, a new failure is reported again.
    serve();
    await act(async () => {
      result.current.handleEvent({ event: "match_reported", data: { match_id: "x", draft_id: "d1" } });
    });
    mockFetch.mockRejectedValue(new ApiError(503, null));
    await act(async () => {
      result.current.handleEvent({ event: "match_reported", data: { match_id: "x", draft_id: "d1" } });
    });
    expect(mockNotifyError).toHaveBeenCalledTimes(2);
  });

  it("a late answer of an earlier reload does not overwrite a newer one", async () => {
    const { result } = setup([draft("d1", 1)]);
    await waitFor(() => expect(result.current.matchesByDraft.d1).toBeDefined());

    let releaseFirst!: () => void;
    const firstHeld = new Promise<void>((res) => { releaseFirst = res; });
    let call = 0;
    mockFetch.mockImplementation(async (path: string) => {
      const n = call++;
      const isMatches = path.endsWith("/matches");
      // Reload 1 (calls 0 and 1) waits; reload 2 (calls 2 and 3) answers at once.
      if (n < 2) await firstHeld;
      const tag = n < 2 ? "old" : "new";
      return (isMatches ? [match(`d1-${tag}`)] : photoStatus(n < 2 ? 2 : 3)) as never;
    });

    let first!: Promise<void>;
    await act(async () => {
      first = result.current.reloadDraft("d1");
      await result.current.reloadDraft("d1");
    });
    await act(async () => {
      releaseFirst();
      await first;
    });

    expect(result.current.matchesByDraft.d1[0].id).toBe("d1-new");
    expect(result.current.photoStatus.d1.pool_deck_ready).toBe(3);
  });

  it("with photos off loads only matches, also on live events", async () => {
    const refetchDrafts = vi.fn();
    const { result } = renderHookWithProviders(
      () => useDraftDetails("t1", [draft("d1", 1)], refetchDrafts, { photos: false }),
    );
    await waitFor(() => expect(result.current.matchesByDraft.d1).toBeDefined());
    await act(async () => {
      result.current.handleEvent({ event: "match_reported", data: { match_id: "x", draft_id: "d1" } });
    });

    expect(paths()).toEqual([
      "/tournaments/t1/drafts/d1/matches",
      "/tournaments/t1/drafts/d1/matches",
    ]);
    expect(result.current.photoStatus).toEqual({});
    expect(mockNotifyError).not.toHaveBeenCalled();
  });
});

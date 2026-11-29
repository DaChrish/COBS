import { act, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../api/client";
import type { Match, PodStandings } from "../api/types";
import { renderHookWithProviders } from "../test/render";
import { standingsRefreshKey, usePodStandings } from "./usePodStandings";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);

const PODS: PodStandings[] = [
  { pod_id: "p1", pod_number: 1, cube_name: "Vintage", entries: [] },
];

function match(overrides: Partial<Match>): Match {
  return {
    id: "m1",
    pod_id: "p1",
    swiss_round: 1,
    table_number: 1,
    player1_id: "a",
    player1_username: "a",
    player2_id: "b",
    player2_username: "b",
    player1_wins: 0,
    player2_wins: 0,
    is_bye: false,
    reported: false,
    has_conflict: false,
    editable: true,
    p1_reported_p1_wins: null,
    p1_reported_p2_wins: null,
    p2_reported_p1_wins: null,
    p2_reported_p2_wins: null,
    ...overrides,
  };
}

interface Props {
  draftId: string | null;
  refreshKey?: string;
}

function setup(initial: Props) {
  return renderHookWithProviders(
    ({ draftId, refreshKey }: Props) => usePodStandings("t1", draftId, refreshKey),
    { initialProps: initial },
  );
}

beforeEach(() => {
  mockFetch.mockReset();
  mockFetch.mockResolvedValue(PODS as never);
});

describe("usePodStandings", () => {
  it("loads the draft's pod standings", async () => {
    const { result } = setup({ draftId: "d1" });

    await waitFor(() => expect(result.current.pods).toEqual(PODS));
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/drafts/d1/standings");
    expect(result.current.loading).toBe(false);
    expect(result.current.error).toBeNull();
  });

  it("loads nothing without a draft", async () => {
    const { result } = setup({ draftId: null });
    await act(async () => {});

    expect(mockFetch).not.toHaveBeenCalled();
    expect(result.current.pods).toBeNull();
    expect(result.current.loading).toBe(false);
  });

  it("reloads when the refresh key changes", async () => {
    const { result, rerender } = setup({ draftId: "d1", refreshKey: "a" });
    await waitFor(() => expect(result.current.pods).toEqual(PODS));
    expect(mockFetch).toHaveBeenCalledTimes(1);

    rerender({ draftId: "d1", refreshKey: "b" });
    await act(async () => {});
    expect(mockFetch).toHaveBeenCalledTimes(2);

    rerender({ draftId: "d1", refreshKey: "b" });
    await act(async () => {});
    expect(mockFetch).toHaveBeenCalledTimes(2);
  });

  it("does not fetch twice on first load", async () => {
    const { result, rerender } = setup({ draftId: "d1", refreshKey: undefined });
    await waitFor(() => expect(result.current.pods).toEqual(PODS));

    rerender({ draftId: "d1", refreshKey: "a" });
    await act(async () => {});

    expect(mockFetch).toHaveBeenCalledTimes(1);
  });

  it("builds a key that ignores partial reports", () => {
    const open = match({});
    const halfReported = match({ p1_reported_p1_wins: 2, p1_reported_p2_wins: 0 });
    expect(standingsRefreshKey([halfReported], [])).toBe(standingsRefreshKey([open], []));

    const won = match({ reported: true, player1_wins: 2, player2_wins: 0 });
    const lost = match({ reported: true, player1_wins: 0, player2_wins: 2 });
    expect(standingsRefreshKey([won], [])).not.toBe(standingsRefreshKey([lost], []));

    const players = [{ id: "a", dropped: false }, { id: "b", dropped: false }];
    const afterDrop = [{ id: "a", dropped: false }, { id: "b", dropped: true }];
    expect(standingsRefreshKey([won], afterDrop)).not.toBe(standingsRefreshKey([won], players));
  });

  it("builds the same key regardless of order", () => {
    const m1 = match({ id: "m1", reported: true, player1_wins: 2 });
    const m2 = match({ id: "m2" });
    const dropped = [{ id: "x", dropped: true }, { id: "y", dropped: true }];
    expect(standingsRefreshKey([m2, m1], [...dropped].reverse()))
      .toBe(standingsRefreshKey([m1, m2], dropped));
    expect(standingsRefreshKey([m1, m2], dropped)).toBe("m1:1:2-0|m2:0:0-0#x,y");
  });
});

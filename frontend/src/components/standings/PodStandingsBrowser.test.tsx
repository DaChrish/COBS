import { act, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { Draft, PodStandings, PodStandingsEntry } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { PodStandingsBrowser } from "./PodStandingsBrowser";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);
const mobile = vi.hoisted(() => ({ value: false }));
vi.mock("../../hooks/useIsMobile", () => ({ useIsMobile: () => mobile.value }));

function draft(id: string, round: number): Draft {
  return { id, round_number: round, status: "ACTIVE", pods: [] };
}

function entry(id: string, username: string): PodStandingsEntry {
  return {
    player_id: id, username, rank: 1, match_points: 3,
    match_wins: 1, match_losses: 0, match_draws: 0, game_wins: 2, game_losses: 0,
    omw_percent: 0.33, gw_percent: 1, ogw_percent: 0.33, dropped: false,
  };
}

const PODS: PodStandings[] = [
  { pod_id: "p1", pod_number: 1, cube_name: "Vintage", entries: [entry("tp1", "anna")] },
  { pod_id: "p2", pod_number: 2, cube_name: "Legacy", entries: [entry("tp2", "max")] },
];

function standingsCalls(draftId: string) {
  return mockFetch.mock.calls.filter(([path]) => path === `/tournaments/t1/drafts/${draftId}/standings`).length;
}

function tree(drafts: Draft[], highlightPlayerId?: string, refreshKey = "0") {
  return (
    <PodStandingsBrowser tournamentId="t1" drafts={drafts} highlightPlayerId={highlightPlayerId} refreshKey={refreshKey} />
  );
}

/** The headings of the pod cards, top to bottom. */
function podHeadings() {
  return screen.getAllByText(/^Pod \d · /).map((el) => el.textContent);
}

beforeEach(() => {
  mobile.value = false;
  mockFetch.mockReset();
  mockFetch.mockResolvedValue(PODS as never);
});

describe("PodStandingsBrowser", () => {
  it("defaults to the latest draft", async () => {
    renderWithProviders(tree([draft("d1", 1), draft("d2", 2)]));

    expect(await screen.findByText("Pod 1 · Vintage")).toBeInTheDocument();
    expect(standingsCalls("d2")).toBe(1);
    expect(standingsCalls("d1")).toBe(0);
    expect(screen.getByRole("radio", { name: "Draft 2" })).toBeChecked();
  });

  it("lists the player's pod first", async () => {
    renderWithProviders(tree([draft("d1", 1)], "tp2"));

    await screen.findByText("Pod 2 · Legacy");
    expect(podHeadings()).toEqual(["Pod 2 · Legacy", "Pod 1 · Vintage"]);
    const cards = screen.getAllByRole("table").map((table) => table.closest(".mantine-Card-root") as HTMLElement);
    expect(within(cards[0]).getByText(de.podStandings.yourPod)).toBeInTheDocument();
    expect(within(cards[1]).queryByText(de.podStandings.yourPod)).not.toBeInTheDocument();
  });

  it("keeps the pod order without a player", async () => {
    renderWithProviders(tree([draft("d1", 1)]));

    await screen.findByText("Pod 2 · Legacy");
    expect(podHeadings()).toEqual(["Pod 1 · Vintage", "Pod 2 · Legacy"]);
    expect(screen.queryByText(de.podStandings.yourPod)).not.toBeInTheDocument();
  });

  it("falls back when the shown draft is gone", async () => {
    const { rerender } = renderWithProviders(tree([draft("d1", 1), draft("d2", 2)]));
    await screen.findByText("Pod 1 · Vintage");
    expect(standingsCalls("d2")).toBe(1);
    mockFetch.mockImplementation(async (path: string) => {
      if (path.includes("/d2/")) throw new ApiError(404, "Draft not found");
      return PODS as never;
    });

    rerender(tree([draft("d1", 1)], undefined, "1"));

    await waitFor(() => expect(standingsCalls("d1")).toBe(1));
    expect(standingsCalls("d2")).toBe(1);
    expect(await screen.findByText("Pod 1 · Vintage")).toBeInTheDocument();
    expect(screen.queryByText(de.podStandings.loadFailed)).not.toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "Draft 1" })).toBeChecked();
  });

  it("shows a failed load", async () => {
    mockFetch.mockRejectedValue(new ApiError(500, "boom"));
    renderWithProviders(tree([draft("d1", 1)]));

    expect(await screen.findByText(de.podStandings.loadFailed)).toBeInTheDocument();
    expect(screen.getByText("boom")).toBeInTheDocument();
  });

  it("says when there are no drafts", async () => {
    renderWithProviders(tree([]));
    await act(async () => {});

    expect(screen.getByText(de.podStandings.noDrafts)).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("uses a select beyond four drafts", async () => {
    const four = [1, 2, 3, 4].map((n) => draft(`d${n}`, n));
    const { unmount } = renderWithProviders(tree(four));
    await screen.findByText("Pod 1 · Vintage");
    expect(screen.getByRole("radio", { name: "Draft 4" })).toBeChecked();
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    unmount();

    renderWithProviders(tree([...four, draft("d5", 5)]));
    await screen.findByText("Pod 1 · Vintage");
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: de.hub.drafts })).toHaveValue("Draft 5");
    expect(standingsCalls("d5")).toBe(1);
  });

  it("uses a smaller card padding on a phone", async () => {
    const { unmount } = renderWithProviders(tree([draft("d1", 1)]));
    const wide = (await screen.findByText("Pod 1 · Vintage")).closest(".mantine-Card-root") as HTMLElement;
    expect(wide.getAttribute("style")).toContain("--card-padding: var(--mantine-spacing-sm)");
    unmount();

    mobile.value = true;
    renderWithProviders(tree([draft("d1", 1)]));
    const narrow = (await screen.findByText("Pod 1 · Vintage")).closest(".mantine-Card-root") as HTMLElement;
    expect(narrow.getAttribute("style")).toContain("--card-padding: var(--mantine-spacing-xs)");
  });
});

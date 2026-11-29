import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { Match, PodStandings, PodStandingsEntry } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { AdminPodStandings } from "./AdminPodStandings";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);
const STANDINGS_PATH = "/tournaments/t1/drafts/d1/standings";

function entry(id: string, username: string, points: number): PodStandingsEntry {
  return {
    player_id: id, username, rank: 1, match_points: points,
    match_wins: points / 3, match_losses: 0, match_draws: 0,
    game_wins: points > 0 ? 2 : 0, game_losses: 0,
    omw_percent: 0.33, gw_percent: points > 0 ? 1 : 0.33, ogw_percent: 0.33, dropped: false,
  };
}

const STANDINGS: PodStandings[] = [
  { pod_id: "p1", pod_number: 1, cube_name: "Vintage", entries: [entry("tp1", "anna", 3)] },
  { pod_id: "p2", pod_number: 2, cube_name: "Legacy", entries: [entry("tp2", "max", 3), entry("tp3", "eva", 0)] },
];

function match(overrides: Partial<Match> = {}): Match {
  return {
    id: "m1", pod_id: "p2", swiss_round: 1, table_number: 1,
    player1_id: "tp2", player1_username: "max", player2_id: "tp3", player2_username: "eva",
    player1_wins: 2, player2_wins: 0, is_bye: false, reported: true, has_conflict: false, editable: true,
    p1_reported_p1_wins: null, p1_reported_p2_wins: null, p2_reported_p1_wins: null, p2_reported_p2_wins: null,
    ...overrides,
  };
}

const PLAYERS = [{ id: "tp2", dropped: false }, { id: "tp3", dropped: false }];

function tree(podMatches: Match[], players = PLAYERS) {
  return (
    <AdminPodStandings tournamentId="t1" draftId="d1" podId="p2" podMatches={podMatches} players={players} />
  );
}

function standingsCalls() {
  return mockFetch.mock.calls.filter(([path]) => path === STANDINGS_PATH).length;
}

async function open() {
  await userEvent.setup().click(screen.getByRole("button", { name: de.podStandings.show }));
  return screen.findByRole("table");
}

beforeEach(() => {
  mockFetch.mockReset();
  mockFetch.mockResolvedValue(STANDINGS as never);
});

describe("AdminPodStandings", () => {
  it("loads nothing until opened", async () => {
    renderWithProviders(tree([match()]));
    await act(async () => {});

    expect(screen.getByRole("button", { name: de.podStandings.show })).toBeInTheDocument();
    expect(standingsCalls()).toBe(0);
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it("shows the pod's table when opened", async () => {
    renderWithProviders(tree([match()]));

    const table = await open();

    expect(standingsCalls()).toBe(1);
    expect(mockFetch).toHaveBeenCalledWith(STANDINGS_PATH);
    expect(within(table).getByText("max")).toBeInTheDocument();
    expect(within(table).queryByText("anna")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: de.podStandings.hide })).toBeInTheDocument();
  });

  it("reloads when the pod's matches change", async () => {
    const { rerender } = renderWithProviders(tree([match({ reported: false, player1_wins: 0 })]));
    await open();
    expect(standingsCalls()).toBe(1);

    rerender(tree([match()]));
    await act(async () => {});

    expect(standingsCalls()).toBe(2);
  });

  it("reloads when a player drops", async () => {
    const { rerender } = renderWithProviders(tree([match()]));
    await open();
    expect(standingsCalls()).toBe(1);

    rerender(tree([match()], [{ id: "tp2", dropped: true }, PLAYERS[1]]));
    await act(async () => {});

    expect(standingsCalls()).toBe(2);
  });

  it("shows a failed load", async () => {
    mockFetch.mockRejectedValue(new ApiError(500, "boom"));
    renderWithProviders(tree([match()]));

    await userEvent.setup().click(screen.getByRole("button", { name: de.podStandings.show }));

    expect(await screen.findByText(de.podStandings.loadFailed)).toBeInTheDocument();
    expect(screen.getByText("boom")).toBeInTheDocument();
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });
});

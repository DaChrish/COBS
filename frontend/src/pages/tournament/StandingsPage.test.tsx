import { MantineProvider } from "@mantine/core";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { ApiError, apiFetch } from "../../api/client";
import type { Draft, PodStandings, StandingsEntry, TournamentDetail } from "../../api/types";
import type { WSEvent } from "../../hooks/useWebSocket";
import i18n from "../../i18n";
import de from "../../i18n/de.json";
import { StandingsPage } from "./StandingsPage";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../../hooks/useAuth", async () => {
  const { makeAuthUser } = await import("../../test/authUser");
  const user = makeAuthUser({ id: "u2", username: "max" });
  return { useAuth: () => ({ user }) };
});
// The page's live event handler, so a test can send events.
let sendEvent: (event: WSEvent) => void = () => {};
vi.mock("../../hooks/useWebSocket", () => ({
  useWebSocket: (_id: string | undefined, onEvent: (event: WSEvent) => void) => {
    sendEvent = onEvent;
  },
}));

const mockFetch = vi.mocked(apiFetch);

const TOURNAMENT = {
  id: "t1", name: "T", status: "DRAFTING", join_code: "X", max_rounds: 3, is_test: false,
  seed: null, player_count: 2, cube_count: 1,
  players: [
    { id: "tp1", user_id: "u1", username: "anna", match_points: 3, game_wins: 2, game_losses: 0, dropped: false },
    { id: "tp2", user_id: "u2", username: "max", match_points: 3, game_wins: 2, game_losses: 0, dropped: false },
  ],
  cubes: [],
} as unknown as TournamentDetail;

function standing(id: string, username: string): StandingsEntry {
  return {
    player_id: id, username, match_points: 3, match_wins: 1, match_losses: 0, match_draws: 0,
    game_wins: 2, game_losses: 0, omw_percent: 0.33, gw_percent: 1, ogw_percent: 0.33, dropped: false,
  };
}

const STANDINGS = [standing("tp1", "anna"), standing("tp2", "max")];

const PODS: PodStandings[] = [
  { pod_id: "p1", pod_number: 1, cube_name: "Vintage", entries: [{ ...standing("tp1", "anna"), rank: 1 }] },
  { pod_id: "p2", pod_number: 2, cube_name: "Legacy", entries: [{ ...standing("tp2", "max"), rank: 1 }] },
];

function draft(id: string, round: number): Draft {
  return { id, round_number: round, status: "ACTIVE", pods: [] };
}

/** Server state. */
let drafts: Draft[];
let gone: Set<string>;

function calls(path: string) {
  return mockFetch.mock.calls.filter(([p]) => p === path).length;
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

beforeEach(() => {
  mockFetch.mockReset();
  drafts = [draft("d1", 1), draft("d2", 2)];
  gone = new Set();
  mockFetch.mockImplementation(async (path: string) => {
    if (path === "/tournaments/t1") return TOURNAMENT as never;
    if (path === "/tournaments/t1/standings") return STANDINGS as never;
    if (path === "/tournaments/t1/drafts") return drafts as never;
    const m = path.match(/^\/tournaments\/t1\/drafts\/([^/]+)\/standings$/);
    if (m) {
      if (gone.has(m[1])) throw new ApiError(404, "Draft not found");
      return PODS as never;
    }
    throw new Error(`unexpected GET ${path}`);
  });
});

afterEach(() => {
  vi.restoreAllMocks();
});

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MantineProvider>
        <MemoryRouter initialEntries={["/tournament/t1/standings"]}>
          <Routes>
            <Route path="/tournament/:id/standings" element={<StandingsPage />} />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </I18nextProvider>,
  );
}

async function openPods() {
  const user = userEvent.setup();
  renderPage();
  await screen.findByRole("cell", { name: "anna" });
  await user.click(screen.getByText(de.standings.modePods));
  await screen.findByText("Pod 2 · Legacy");
  return user;
}

describe("StandingsPage", () => {
  it("switches between tournament and pod tables", async () => {
    const user = userEvent.setup();
    renderPage();

    expect(await screen.findByRole("cell", { name: "anna" })).toBeInTheDocument();
    expect(screen.getByRole("radio", { name: de.standings.modeTournament })).toBeChecked();
    expect(screen.queryByText(/^Pod \d · /)).not.toBeInTheDocument();

    await user.click(screen.getByText(de.standings.modePods));

    expect(await screen.findByText("Pod 2 · Legacy")).toBeInTheDocument();
    // The own pod (max is tp2) comes first.
    expect(screen.getAllByText(/^Pod \d · /).map((el) => el.textContent)).toEqual(["Pod 2 · Legacy", "Pod 1 · Vintage"]);
    expect(screen.getByText(de.podStandings.yourPod)).toBeInTheDocument();
    expect(calls("/tournaments/t1/drafts/d2/standings")).toBe(1);

    await user.click(screen.getByText(de.standings.modeTournament));
    expect(screen.queryByText(/^Pod \d · /)).not.toBeInTheDocument();
  });

  it("loads the drafts only once Pods is chosen", async () => {
    const user = userEvent.setup();
    renderPage();
    await screen.findByRole("cell", { name: "anna" });
    const standingsBefore = calls("/tournaments/t1/standings");

    await act(async () => sendEvent({ event: "match_reported", data: {} }));
    await waitFor(() => expect(calls("/tournaments/t1/standings")).toBe(standingsBefore + 1));
    expect(calls("/tournaments/t1/drafts")).toBe(0);

    await user.click(screen.getByText(de.standings.modePods));
    await screen.findByText("Pod 2 · Legacy");
    expect(calls("/tournaments/t1/drafts")).toBe(1);

    // Back on the tournament table the drafts stay live for the next switch.
    await user.click(screen.getByText(de.standings.modeTournament));
    await act(async () => sendEvent({ event: "match_reported", data: {} }));
    await waitFor(() => expect(calls("/tournaments/t1/drafts")).toBe(2));
  });

  it("reloads both tables on match_reported", async () => {
    await openPods();
    const standingsBefore = calls("/tournaments/t1/standings");
    const podsBefore = calls("/tournaments/t1/drafts/d2/standings");

    await act(async () => sendEvent({ event: "match_reported", data: {} }));

    await waitFor(() => expect(calls("/tournaments/t1/drafts/d2/standings")).toBe(podsBefore + 1));
    expect(calls("/tournaments/t1/standings")).toBe(standingsBefore + 1);
  });

  it("ignores events that do not touch the standings", async () => {
    await openPods();
    const before = mockFetch.mock.calls.length;

    await act(async () => sendEvent({ event: "timer_update", data: {} }));

    expect(mockFetch.mock.calls.length).toBe(before);
  });

  it("shows no 404 flash after draft_reset", async () => {
    await openPods();
    const noError = () => {
      expect(screen.queryByText(de.podStandings.loadFailed)).not.toBeInTheDocument();
      expect(screen.queryByText(de.errors.server.draftNotFound)).not.toBeInTheDocument();
    };
    const d2Before = calls("/tournaments/t1/drafts/d2/standings");
    drafts = [draft("d1", 1)];
    gone.add("d2");

    await act(async () => sendEvent({ event: "draft_reset", data: { draft_id: "d2" } }));
    noError();
    await waitFor(() => expect(calls("/tournaments/t1/drafts/d1/standings")).toBe(1));
    noError();
    await screen.findByText("Pod 2 · Legacy");
    noError();
    await act(async () => {});
    noError();

    expect(calls("/tournaments/t1/drafts/d2/standings")).toBe(d2Before);
    expect(screen.getByRole("radio", { name: "Draft 1" })).toBeChecked();
  });

  it("shows a failed load of the tournament table", async () => {
    const base = mockFetch.getMockImplementation()!;
    mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === "/tournaments/t1/standings") throw new ApiError(500, "boom");
      return base(path, init);
    });
    renderPage();

    expect(await screen.findByText(de.standings.loadFailed)).toBeInTheDocument();
    expect(screen.getByText("boom")).toBeInTheDocument();
  });

  it("keeps the last tournament table on a failed reload", async () => {
    renderPage();
    await screen.findByRole("cell", { name: "anna" });
    const base = mockFetch.getMockImplementation()!;
    mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
      if (path === "/tournaments/t1/standings") throw new ApiError(500, "boom");
      return base(path, init);
    });

    await act(async () => sendEvent({ event: "match_reported", data: {} }));

    expect(await screen.findByText(de.standings.loadFailed)).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "anna" })).toBeInTheDocument();
  });

  it("renders after loading without a hook-order error", async () => {
    const consoleError = vi.spyOn(console, "error");
    const standings = deferred<StandingsEntry[]>();
    const base = mockFetch.getMockImplementation()!;
    mockFetch.mockImplementation(async (path: string, init?: RequestInit) =>
      path === "/tournaments/t1/standings" ? (standings.promise as never) : base(path, init));
    renderPage();
    await act(async () => {});
    expect(screen.queryByRole("table")).not.toBeInTheDocument();

    await act(async () => standings.resolve(STANDINGS));

    expect(await screen.findByRole("cell", { name: "anna" })).toBeInTheDocument();
    expect(consoleError).not.toHaveBeenCalled();
  });
});

import { MantineProvider } from "@mantine/core";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import { Route, Routes, MemoryRouter } from "react-router-dom";
import { apiFetch } from "../../api/client";
import type { Draft, TournamentDetail } from "../../api/types";
import type { WSEvent } from "../../hooks/useWebSocket";
import i18n from "../../i18n";
import { HubPage } from "./HubPage";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
const mockFetch = vi.mocked(apiFetch);

vi.mock("../../hooks/useAuth", async () => {
  const { makeAuthUser } = await import("../../test/authUser");
  const user = makeAuthUser({ id: "u1", username: "max" });
  return { useAuth: () => ({ user }) };
});

// The page's live event handler, so a test can send events.
let sendEvent: (event: WSEvent) => void = () => {};
vi.mock("../../hooks/useWebSocket", () => ({
  useWebSocket: (_id: string | undefined, onEvent: (event: WSEvent) => void) => {
    sendEvent = onEvent;
  },
}));

const tournamentBase = {
  id: "t1", name: "Cube Night", status: "SETUP", join_code: "X", max_rounds: 3, is_test: true,
  seed: null, player_count: 2, cube_count: 1,
  players: [
    { id: "tp9", user_id: "u9", username: "eva", match_points: 0, game_wins: 0, game_losses: 0, dropped: false },
    { id: "tp1", user_id: "u1", username: "max", match_points: 0, game_wins: 0, game_losses: 0, dropped: false },
  ],
  cubes: [],
} as unknown as TournamentDetail;
let tournament: TournamentDetail;
let drafts: Draft[] = [];

const ACTIVE_DRAFT: Draft = {
  id: "d1", round_number: 1, status: "ACTIVE",
  pods: [{
    id: "p1", pod_number: 1, pod_size: 8, cube_name: "Vintage", cube_id: "c1", timer_ends_at: null, timer_paused_remaining: null,
    players: [{ tournament_player_id: "tp1", username: "max", seat_number: 1, vote: null, match_points: 0 }],
  }],
};

/** The tournament with the own player (max, tp1) changed. */
function withMe(change: { dropped?: boolean; status?: string }): TournamentDetail {
  return {
    ...tournamentBase,
    status: (change.status ?? tournamentBase.status) as TournamentDetail["status"],
    players: tournamentBase.players.map((p) => (p.id === "tp1" ? { ...p, dropped: change.dropped ?? false } : p)),
  };
}

const refetch: Record<string, ReturnType<typeof vi.fn>> = {};

vi.mock("../../hooks/useApi", () => ({
  useApi: (path: string) => {
    refetch[path] ??= vi.fn();
    const data = path === "/tournaments/t1" ? tournament : path === "/tournaments/t1/drafts" ? drafts : [];
    return { data, error: null, loading: false, refetch: refetch[path] };
  },
}));

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MantineProvider>
        <MemoryRouter initialEntries={["/tournament/t1"]}>
          <Routes>
            <Route path="/tournament/:id" element={<HubPage />} />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </I18nextProvider>
  );
}

function send(event: string) {
  act(() => sendEvent({ event, data: {} }));
}

const tournamentRefetch = () => refetch["/tournaments/t1"];
const draftsRefetch = () => refetch["/tournaments/t1/drafts"];

beforeEach(() => {
  for (const key of Object.keys(refetch)) delete refetch[key];
  sendEvent = () => {};
  tournament = tournamentBase;
  drafts = [];
  mockFetch.mockReset();
  mockFetch.mockResolvedValue({ ok: true } as never);
});

describe("HubPage live events", () => {
  it("refetches the tournament when the status changes", () => {
    renderPage();
    expect(screen.getByText("Cube Night")).toBeInTheDocument();

    send("status_changed");

    expect(tournamentRefetch()).toHaveBeenCalledTimes(1);
    expect(draftsRefetch()).toHaveBeenCalledTimes(1);
  });

  it("refetches only the drafts on other draft events", () => {
    renderPage();

    send("pairings_ready");
    send("match_reported");

    expect(tournamentRefetch()).not.toHaveBeenCalled();
    expect(draftsRefetch()).toHaveBeenCalledTimes(2);
  });

  it("refetches the drafts after a reset or a cube swap", () => {
    renderPage();

    send("round_reset");
    send("draft_reset");
    send("pod_changed");

    expect(draftsRefetch()).toHaveBeenCalledTimes(3);
  });

  it("refetches everything after a reconnect", () => {
    renderPage();

    send("reconnected");

    expect(tournamentRefetch()).toHaveBeenCalledTimes(1);
    expect(draftsRefetch()).toHaveBeenCalledTimes(1);
  });

  it("refetches the tournament when a player drops", () => {
    renderPage();

    send("player_dropped");

    expect(tournamentRefetch()).toHaveBeenCalledTimes(1);
  });

  it("refetches the tournament when a player joins", () => {
    renderPage();

    send("player_joined");

    expect(tournamentRefetch()).toHaveBeenCalledTimes(1);
    expect(draftsRefetch()).not.toHaveBeenCalled();
  });
});

describe("HubPage self-drop", () => {
  it("lets a player drop themselves after confirming", async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(screen.getByRole("button", { name: "Aus dem Turnier austreten" }));
    const dialog = await screen.findByRole("dialog", { name: "Aus dem Turnier austreten?" });
    expect(within(dialog).getByText("Alle Karten sind beim Admin abzugeben, und das wird geprüft.")).toBeInTheDocument();
    expect(within(dialog).getByText("Lade danach im aktuellen Draft dein RETURNED-Foto hoch.")).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalled();

    await user.click(within(dialog).getByRole("button", { name: "Austreten" }));

    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/players/tp1/drop", { method: "PATCH" });
    await waitFor(() => expect(tournamentRefetch()).toHaveBeenCalledTimes(1));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("keeps the dialog open with the reason when the drop fails", async () => {
    mockFetch.mockRejectedValue(new TypeError("Failed to fetch"));
    const user = userEvent.setup();
    renderPage();

    await user.click(screen.getByRole("button", { name: "Aus dem Turnier austreten" }));
    const dialog = await screen.findByRole("dialog", { name: "Aus dem Turnier austreten?" });
    await user.click(within(dialog).getByRole("button", { name: "Austreten" }));

    expect(await within(dialog).findByText(/^Austragen fehlgeschlagen: /)).toBeInTheDocument();
    expect(tournamentRefetch()).not.toHaveBeenCalled();
  });

  it("shows 'Du bist ausgetreten.' instead of the button when dropped", () => {
    tournament = withMe({ dropped: true, status: "DRAFTING" });
    renderPage();

    expect(screen.getByText("Du bist ausgetreten.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aus dem Turnier austreten" })).not.toBeInTheDocument();
  });

  it("offers no drop button in a finished tournament", () => {
    tournament = withMe({ status: "FINISHED" });
    renderPage();

    expect(screen.getByText("Cube Night")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aus dem Turnier austreten" })).not.toBeInTheDocument();
  });
});

describe("HubPage casual", () => {
  const casual = (status: string) =>
    ({ ...withMe({ status }), is_casual: true }) as TournamentDetail;

  it("casual hub has no vote buttons and a waiting text in SETUP", () => {
    tournament = casual("SETUP");
    renderPage();

    expect(screen.getByText("Warte, bis der Turnierleiter den Draft startet.")).toBeInTheDocument();
    expect(screen.queryByText(/Voting/)).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Jetzt abstimmen" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Meine Votes" })).not.toBeInTheDocument();
  });

  it("casual hub shows the draft card after status_changed instead of waiting", () => {
    tournament = casual("SETUP");
    const { rerender } = renderPage();
    expect(screen.getByText(i18n.t("hub.waitingForAdmin"))).toBeInTheDocument();

    send("status_changed");
    expect(tournamentRefetch()).toHaveBeenCalledTimes(1);
    expect(draftsRefetch()).toHaveBeenCalledTimes(1);

    // The reloaded tournament and drafts arrive.
    tournament = casual("DRAFTING");
    drafts = [ACTIVE_DRAFT];
    rerender(
      <I18nextProvider i18n={i18n}>
        <MantineProvider>
          <MemoryRouter initialEntries={["/tournament/t1"]}>
            <Routes>
              <Route path="/tournament/:id" element={<HubPage />} />
            </Routes>
          </MemoryRouter>
        </MantineProvider>
      </I18nextProvider>
    );

    expect(screen.queryByText(i18n.t("hub.waitingForAdmin"))).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: i18n.t("hub.goToDraft") })).toBeInTheDocument();
  });

  it.each(["DRAFTING", "FINISHED"])("casual hub offers no 'Meine Votes' in %s", (status) => {
    tournament = casual(status);
    drafts = [ACTIVE_DRAFT];
    renderPage();

    expect(screen.getAllByRole("button", { name: /Standings|Endergebnis/ }).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Meine Votes" })).not.toBeInTheDocument();
  });

  it("self-drop in casual has no RETURNED hint", async () => {
    tournament = casual("DRAFTING");
    drafts = [ACTIVE_DRAFT];
    const user = userEvent.setup();
    renderPage();

    await user.click(screen.getByRole("button", { name: "Aus dem Turnier austreten" }));
    const dialog = await screen.findByRole("dialog", { name: "Aus dem Turnier austreten?" });
    expect(within(dialog).getByText("Alle Karten sind beim Admin abzugeben, und das wird geprüft.")).toBeInTheDocument();
    expect(within(dialog).queryByText(/RETURNED/)).not.toBeInTheDocument();
  });

  it("normal tournament keeps 'Meine Votes' and the voting wait text", () => {
    tournament = withMe({ status: "DRAFTING" });
    drafts = [ACTIVE_DRAFT];
    const { unmount } = renderPage();
    expect(screen.getByRole("button", { name: "Meine Votes" })).toBeInTheDocument();
    unmount();

    tournament = withMe({ status: "SETUP" });
    renderPage();
    expect(screen.getByText("Das Turnier wurde noch nicht gestartet. Voting beginnt bald.")).toBeInTheDocument();
  });
});

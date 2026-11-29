import { MantineProvider } from "@mantine/core";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import { Route, Routes, MemoryRouter } from "react-router-dom";
import { apiFetch } from "../../api/client";
import type { TournamentDetail } from "../../api/types";
import type { WSEvent } from "../../hooks/useWebSocket";
import i18n from "../../i18n";
import { HubPage } from "./HubPage";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
const mockFetch = vi.mocked(apiFetch);

vi.mock("../../hooks/useAuth", () => ({
  useAuth: () => ({ user: { id: "u1", username: "max", is_admin: false } }),
}));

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
    const data = path === "/tournaments/t1" ? tournament : [];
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

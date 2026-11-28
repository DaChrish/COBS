import { MantineProvider } from "@mantine/core";
import { act, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import { Route, Routes, MemoryRouter } from "react-router-dom";
import type { TournamentDetail } from "../../api/types";
import type { WSEvent } from "../../hooks/useWebSocket";
import i18n from "../../i18n";
import { HubPage } from "./HubPage";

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

const tournament = {
  id: "t1", name: "Cube Night", status: "SETUP", join_code: "X", max_rounds: 3, is_test: true,
  seed: null, player_count: 1, cube_count: 1,
  players: [{ id: "tp1", user_id: "u1", username: "max", match_points: 0, game_wins: 0, game_losses: 0, dropped: false }],
  cubes: [],
} as unknown as TournamentDetail;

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

  it("refetches everything after a reconnect", () => {
    renderPage();

    send("reconnected");

    expect(tournamentRefetch()).toHaveBeenCalledTimes(1);
    expect(draftsRefetch()).toHaveBeenCalledTimes(1);
  });
});

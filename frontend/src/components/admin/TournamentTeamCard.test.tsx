import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MantineProvider } from "@mantine/core";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import i18n from "../../i18n";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { TeamMember, UserSummary } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { notifyError } from "../../utils/notify";
import { TournamentTeamCard } from "./TournamentTeamCard";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));
/** The logged-in account is "anna" (u1), a member of the team. */
const authUser = { id: "u1" };
const refreshUser = vi.fn();
vi.mock("../../hooks/useAuth", () => ({ useAuth: () => ({ user: authUser, refreshUser }) }));

const mockFetch = vi.mocked(apiFetch);
const mockNotifyError = vi.mocked(notifyError);

const ANNA: TeamMember = { user_id: "u1", username: "anna", first_name: "Anna", last_name: "Alt" };
const BEN: TeamMember = { user_id: "u2", username: "ben", first_name: null, last_name: null };
const CARLA: UserSummary = { id: "u3", username: "carla", first_name: "Carla", last_name: "Corn" };

/** The team on the server; a path mapped to an Error rejects with it. */
let team: TeamMember[];
let failures: Record<string, Error>;

beforeEach(() => {
  mockFetch.mockReset();
  mockNotifyError.mockReset();
  refreshUser.mockReset();
  refreshUser.mockResolvedValue(undefined);
  team = [ANNA, BEN];
  failures = {};
  mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${path}`;
    if (key in failures) throw failures[key];
    if (path.startsWith("/users?q=")) return [CARLA] as never;
    if (key === "POST /tournaments/t1/team") {
      team = [...team, { user_id: CARLA.id, username: CARLA.username, first_name: "Carla", last_name: "Corn" }];
    }
    const removed = key.match(/^DELETE \/tournaments\/t1\/team\/(.+)$/);
    if (removed) team = team.filter((m) => m.user_id !== removed[1]);
    return team as never;
  });
});

function row(username: string) {
  return screen.getByText(username, { exact: true }).closest("tr")!;
}

function renderCard() {
  renderWithProviders(<TournamentTeamCard tournamentId="t1" />);
}

/** Types a search, lets the pause pass and picks the option. */
async function pick(option: string) {
  const input = screen.getByRole("textbox", { name: de.team.pick });
  fireEvent.focus(input);
  fireEvent.click(input);
  fireEvent.change(input, { target: { value: "ca" } });
  await act(async () => {
    vi.advanceTimersByTime(300);
  });
  fireEvent.click(await screen.findByRole("option", { name: option, hidden: true }));
}

describe("TournamentTeamCard", () => {
  it("lists the team", async () => {
    renderCard();

    expect(await screen.findByText("anna")).toBeInTheDocument();
    expect(within(row("anna")).getByText("Anna Alt")).toBeInTheDocument();
    expect(screen.getByText("ben")).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/team");
  });

  it("adds a picked user", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    renderCard();
    await screen.findByText("anna");
    const add = screen.getByRole("button", { name: de.team.add });
    // Nobody picked yet.
    expect(add).toBeDisabled();

    const input = screen.getByRole("textbox", { name: de.team.pick });
    fireEvent.focus(input);
    fireEvent.click(input);
    fireEvent.change(input, { target: { value: "ca" } });
    await act(async () => {
      vi.advanceTimersByTime(300);
    });
    fireEvent.click(await screen.findByRole("option", { name: "carla (Carla Corn)", hidden: true }));
    fireEvent.click(add);

    await waitFor(() => expect(screen.getByText("carla")).toBeInTheDocument());
    const post = mockFetch.mock.calls.find(([, init]) => init?.method === "POST")!;
    expect(post[0]).toBe("/tournaments/t1/team");
    expect(JSON.parse(String(post[1]?.body))).toEqual({ user_id: "u3" });
    // The picker starts empty again.
    expect(screen.getByRole("textbox", { name: de.team.pick })).toHaveValue("");
  });

  it("removes a member and shows the list the server sends", async () => {
    renderCard();
    await screen.findByText("ben");
    fireEvent.click(within(row("ben")).getByRole("button", { name: de.team.remove }));

    await waitFor(() => expect(screen.queryByText("ben")).not.toBeInTheDocument());
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/team/u2", { method: "DELETE" });
  });

  it("locks removing the last member", async () => {
    team = [ANNA];
    renderCard();
    await screen.findByText("anna");

    expect(within(row("anna")).getByRole("button", { name: de.team.remove })).toBeDisabled();
    expect(screen.getByText(de.team.lastMember)).toBeInTheDocument();
  });

  it("shows the server's 409", async () => {
    failures["DELETE /tournaments/t1/team/u2"] = new ApiError(409, "Team braucht mindestens eine Person");
    renderCard();
    await screen.findByText("ben");
    fireEvent.click(within(row("ben")).getByRole("button", { name: de.team.remove }));

    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith(de.errors.server.teamNeedsMember));
    expect(screen.getByText("ben")).toBeInTheDocument();
  });

  it("reports a team that cannot be loaded", async () => {
    failures["GET /tournaments/t1/team"] = new TypeError("Failed to fetch");
    renderCard();

    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith(
      `${de.team.loadFailed}: ${de.errors.noConnection}`,
    ));
  });

  it("deselecting the picked user locks adding", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    renderCard();
    await screen.findByText("anna");
    await pick("carla (Carla Corn)");
    const add = screen.getByRole("button", { name: de.team.add });
    expect(add).toBeEnabled();

    // Clicking the chosen option again clears the choice (Mantine's allowDeselect).
    fireEvent.click(screen.getByRole("textbox", { name: de.team.pick }));
    fireEvent.click(await screen.findByRole("option", { name: "carla (Carla Corn)", hidden: true }));

    expect(add).toBeDisabled();
    fireEvent.click(add);
    expect(mockFetch.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  });

  it("goes back to the overview after removing oneself without access left", async () => {
    // After the removal the team answers 403: no other right to this tournament.
    let removed = false;
    const base = mockFetch.getMockImplementation()!;
    mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "DELETE") removed = true;
      else if (removed && path === "/tournaments/t1/team") {
        throw new ApiError(403, "Kein Zugriff auf dieses Turnier");
      }
      return base(path, init);
    });
    render(
      <I18nextProvider i18n={i18n}>
        <MantineProvider>
          <MemoryRouter initialEntries={["/admin/tournament/t1"]}>
            <Routes>
              <Route path="/admin/tournament/:id" element={<TournamentTeamCard tournamentId="t1" />} />
              <Route path="/admin" element={<p>overview</p>} />
            </Routes>
          </MemoryRouter>
        </MantineProvider>
      </I18nextProvider>,
    );
    await screen.findByText("anna");
    fireEvent.click(within(row("anna")).getByRole("button", { name: de.team.remove }));

    expect(await screen.findByText("overview")).toBeInTheDocument();
    expect(refreshUser).toHaveBeenCalled();
    expect(mockNotifyError).not.toHaveBeenCalled();
  });

  it("stays after removing oneself while still managing the tournament", async () => {
    renderCard();
    await screen.findByText("anna");
    fireEvent.click(within(row("anna")).getByRole("button", { name: de.team.remove }));

    await waitFor(() => expect(screen.queryByText("anna")).not.toBeInTheDocument());
    // Access checked again, still granted (e.g. TO of the area): the card stays.
    await waitFor(() => expect(mockFetch.mock.calls.filter(([p, i]) => p === "/tournaments/t1/team" && !i)).toHaveLength(2));
    expect(screen.getByText("ben")).toBeInTheDocument();
    expect(refreshUser).not.toHaveBeenCalled();
  });
});

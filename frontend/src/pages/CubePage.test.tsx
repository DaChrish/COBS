import { MantineProvider } from "@mantine/core";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { ApiError, apiFetch } from "../api/client";
import type { Cube, CubeOverview } from "../api/types";
import type { AuthUser } from "../hooks/useAuth";
import de from "../i18n/de.json";
import i18n from "../i18n";
import { makeAuthUser } from "../test/authUser";
import { notifyError } from "../utils/notify";
import { CubePage } from "./CubePage";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
const mockFetch = vi.mocked(apiFetch);
vi.mock("../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));

let authUser: AuthUser | null = null;
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ user: authUser }),
}));

const CUBE: Cube = {
  id: "c1", cubecobra_id: null, name: "Vintage", description: "", notes: "",
  image_url: null, artist: null, max_players: null,
  owner: { id: "u1", username: "anna" },
};

function overview(overrides: Partial<CubeOverview> = {}): CubeOverview {
  return {
    cube: {
      id: "c1", name: "Vintage", description: "", notes: "", image_url: null, artist: null,
      owner: { id: "u1", username: "anna" },
    },
    usages: [{
      tournament_id: "t1", tournament_name: "Winter Open", date: "2026-11-01T18:00:00Z",
      draft_round: 1, pod_number: 2, player_count: 8,
    }],
    votes: [{ tournament_id: "t1", tournament_name: "Winter Open", desired: 3, neutral: 2, avoid: 1 }],
    vote_totals: { desired: 3, neutral: 2, avoid: 1 },
    decks: [
      { rank: 1, username: "bert", tournament_name: "Winter Open", draft_round: 1, pod_number: 2, url: "/uploads/a.jpg" },
      { rank: 2, username: "carla", tournament_name: "Winter Open", draft_round: 1, pod_number: 2, url: "/uploads/b.jpg" },
    ],
    totals: { tournaments: 1, pods: 1, players: 8 },
    ...overrides,
  };
}

let data: CubeOverview | Error;
let fullCube: Cube | Error;

beforeEach(() => {
  authUser = null;
  data = overview();
  fullCube = CUBE;
  vi.mocked(notifyError).mockReset();
  mockFetch.mockReset();
  mockFetch.mockImplementation((async (path: string) => {
    if (path === "/cubes/c1/overview") {
      if (data instanceof Error) throw data;
      return data;
    }
    if (path === "/cubes/c1") {
      if (fullCube instanceof Error) throw fullCube;
      return fullCube;
    }
    throw new Error(`unexpected ${path}`);
  }) as never);
});

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MantineProvider>
        <MemoryRouter initialEntries={["/cubes/c1"]}>
          <Routes>
            <Route path="/cubes/:cubeId" element={<CubePage />} />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </I18nextProvider>,
  );
}

describe("CubePage", () => {
  it("groups decks by place and shows only the username", async () => {
    renderPage();
    const first = await screen.findByRole("region", { name: "Platz 1" });
    const second = screen.getByRole("region", { name: "Platz 2" });
    expect(within(first).getByText("bert")).toBeInTheDocument();
    expect(within(second).getByText("carla")).toBeInTheDocument();
    expect(within(first).queryByText(/Winter Open/)).toBeNull();
    expect(within(first).queryByText("carla")).toBeNull();
  });

  it("names tournament, draft and pod in the full-screen viewer", async () => {
    renderPage();
    const first = await screen.findByRole("region", { name: "Platz 1" });
    await act(async () => {
      fireEvent.click(within(first).getByRole("img", { name: "bert" }));
    });
    expect(await screen.findByText("Winter Open · Draft 1 · Pod 2")).toBeInTheDocument();
  });

  it("links each usage to the tournament gallery", async () => {
    renderPage();
    const link = await screen.findByRole("link", { name: de.cubePage.photos, hidden: true });
    expect(link).toHaveAttribute("href", "/cube/t1/c1");
  });

  it("offers the zip once there is a usage", async () => {
    renderPage();
    const zip = await screen.findByRole("link", { name: de.cubePage.downloadZip });
    expect(zip).toHaveAttribute("href", "/api/cubes/c1/overview.zip");
  });

  it("offers no zip without a usage", async () => {
    data = overview({ usages: [], votes: [], decks: [], totals: { tournaments: 0, pods: 0, players: 0 } });
    renderPage();
    expect(await screen.findByText("Noch keine abgeschlossenen Einsätze.")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: de.cubePage.downloadZip })).toBeNull();
  });

  it.each([
    ["the owner", makeAuthUser({ id: "u1" }), true],
    ["an organizer", makeAuthUser({ id: "u9", can_create_tournaments: true }), true],
    ["another player", makeAuthUser({ id: "u9" }), false],
    ["a visitor without login", null, false],
  ])("shows 'Bearbeiten' to %s: %s", async (_who, user, visible) => {
    authUser = user;
    renderPage();
    await screen.findByRole("heading", { name: "Vintage" });
    const edit = screen.queryByRole("button", { name: de.cubePage.edit });
    if (visible) expect(edit).toBeInTheDocument();
    else expect(edit).toBeNull();
  });

  it("lets the owner edit without the owner field", async () => {
    authUser = makeAuthUser({ id: "u1" });
    renderPage();
    const edit = await screen.findByRole("button", { name: de.cubePage.edit });
    await act(async () => {
      fireEvent.click(edit);
    });
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).queryByRole("textbox", { name: de.adminCubes.owner })).toBeNull();
  });

  it("shows a not-found text on 404", async () => {
    data = new ApiError(404, "Cube not found");
    renderPage();
    expect(await screen.findByText(de.cubePage.notFound)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: de.auth.retry })).toBeNull();
  });

  it("shows other load errors with a retry instead of not found", async () => {
    data = new ApiError(500, null);
    renderPage();
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(`${de.cubePage.loadFailed}: `);
    expect(screen.queryByText(de.cubePage.notFound)).toBeNull();

    data = overview();
    await act(async () => {
      fireEvent.click(within(alert).getByRole("button", { name: de.auth.retry }));
    });
    expect(await screen.findByRole("heading", { name: "Vintage" })).toBeInTheDocument();
  });

  it("reports a failed load of the editable cube and retries on click", async () => {
    authUser = makeAuthUser({ id: "u1" });
    fullCube = new ApiError(500, null);
    renderPage();
    const edit = await screen.findByRole("button", { name: de.cubePage.edit });
    await vi.waitFor(() => expect(notifyError).toHaveBeenCalledTimes(1));
    expect(vi.mocked(notifyError).mock.calls[0][0]).toMatch(new RegExp(`^${de.cubePage.editLoadFailed}: `));
    expect(screen.queryByRole("dialog")).toBeNull();

    fullCube = CUBE;
    await act(async () => {
      fireEvent.click(edit);
    });
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });
});

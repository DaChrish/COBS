import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { Draft, Match, Pod, TournamentCube } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import { CubeSwapModal } from "./CubeSwapModal";
import { ResetDraftModal } from "./ResetDraftModal";
import { ResetRoundModal } from "./ResetRoundModal";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);

function makePod(overrides: Partial<Pod> = {}): Pod {
  return {
    id: "p1", pod_number: 1, pod_size: 8, cube_name: "Vintage", cube_id: "c1",
    timer_ends_at: null, timer_paused_remaining: null, players: [],
    ...overrides,
  };
}

function makeDraft(pods: Pod[]): Draft {
  return { id: "d1", round_number: 2, status: "ACTIVE", pods };
}

function match(overrides: Partial<Match> = {}): Match {
  return {
    id: "m", pod_id: "p1", swiss_round: 2, table_number: 1,
    player1_id: "a", player1_username: "A", player2_id: "b", player2_username: "B",
    player1_wins: 0, player2_wins: 0, is_bye: false, reported: false, has_conflict: false, editable: true,
    p1_reported_p1_wins: null, p1_reported_p2_wins: null, p2_reported_p1_wins: null, p2_reported_p2_wins: null,
    ...overrides,
  };
}

function cube(cubeId: string, name: string): TournamentCube {
  return {
    id: `tc-${cubeId}`, cube_id: cubeId, cube_name: name, cube_description: "", cube_notes: "",
    cube_image_url: null, cube_artist: null, max_players: null,
  };
}

function lastBody() {
  const init = mockFetch.mock.calls.at(-1)?.[1];
  return JSON.parse(String(init?.body));
}

beforeEach(() => {
  mockFetch.mockReset();
  mockFetch.mockResolvedValue({} as never);
});

function renderRound(podMatches: Match[]) {
  const onClose = vi.fn();
  const onDone = vi.fn().mockResolvedValue(undefined);
  renderWithProviders(
    <ResetRoundModal tournamentId="t1" draftId="d1" pod={makePod()} podMatches={podMatches}
      onClose={onClose} onDone={onDone} />,
  );
  return { onClose, onDone, user: userEvent.setup() };
}

describe("ResetRoundModal", () => {
  it("round reset without results sends force false", async () => {
    const { onDone, onClose, user } = renderRound([match(), match({ is_bye: true, reported: true })]);

    expect(screen.getByText("Runde 2 von Pod 1 wird gelöscht. Danach kannst du neu paaren.")).toBeInTheDocument();
    expect(screen.queryByText(/gehen verloren/)).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Zurücksetzen" }));

    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/drafts/d1/pods/p1/reset-round", expect.objectContaining({ method: "POST" }));
    expect(lastBody()).toEqual({ force: false });
    expect(onClose).toHaveBeenCalled();
  });

  it("round reset names the reported count and sends force", async () => {
    const reported = match({ reported: true, player1_wins: 2 });
    // An earlier round's result does not count: only the last round is deleted.
    const earlier = match({ swiss_round: 1, reported: true });
    const { onDone, user } = renderRound([reported, reported, match({ p1_reported_p1_wins: 2 }), match(), earlier]);

    expect(screen.getByText("3 Ergebnisse sind schon gemeldet und gehen verloren.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Zurücksetzen" }));

    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    expect(lastBody()).toEqual({ force: true });
  });

  it("shows the server's 409 in the dialog and does not retry", async () => {
    mockFetch.mockRejectedValue(
      new ApiError(409, "Runde 2 hat schon 1 gemeldete Ergebnisse. Zurücksetzen bitte bestätigen."),
    );
    const { onDone, onClose, user } = renderRound([match()]);

    await user.click(screen.getByRole("button", { name: "Zurücksetzen" }));

    expect(await screen.findByText(
      "In Runde 2 ist inzwischen 1 Ergebnis gemeldet. Prüfe die Zahlen und bestätige erneut.",
    )).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(onDone).not.toHaveBeenCalled();
    expect(onClose).not.toHaveBeenCalled();
    expect(lastBody()).toEqual({ force: false });
  });

  it("names the action when the round reset fails without a server message", async () => {
    mockFetch.mockRejectedValue(new ApiError(502, null));
    const { onDone, user } = renderRound([match()]);

    await user.click(screen.getByRole("button", { name: "Zurücksetzen" }));

    expect(await screen.findByText(/^Runde zurücksetzen fehlgeschlagen: /)).toBeInTheDocument();
    expect(onDone).not.toHaveBeenCalled();
  });
});

function renderDraft(photoCount: number, draftMatches: Match[] = []) {
  const onClose = vi.fn();
  const onDone = vi.fn().mockResolvedValue(undefined);
  renderWithProviders(
    <ResetDraftModal tournamentId="t1" draft={makeDraft([makePod()])} draftMatches={draftMatches}
      photoCount={photoCount} onClose={onClose} onDone={onDone} />,
  );
  return { onClose, onDone, user: userEvent.setup() };
}

describe("ResetDraftModal", () => {
  it("draft reset with photos offers no confirm button", () => {
    renderDraft(5);

    expect(screen.getByText(
      "Dieser Draft hat 5 Fotos und kann nicht zurückgesetzt werden. Spieler können eigene Fotos löschen.",
    )).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Zurücksetzen" })).not.toBeInTheDocument();
  });

  it("draft reset explains that a new draft gets the same pods", () => {
    renderDraft(0);

    expect(screen.getByText(
      "Ein neu erzeugter Draft teilt die Pods gleich ein, solange sich Spieler, Ergebnisse und Votes nicht ändern. "
      + "Einen falschen Cube korrigierst du mit „Cube tauschen“.",
    )).toBeInTheDocument();
  });

  it("draft reset sends force for reported results", async () => {
    const { onDone, user } = renderDraft(0, [match({ reported: true }), match()]);

    expect(screen.getByText("1 Ergebnis ist schon gemeldet und geht verloren.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Zurücksetzen" }));

    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/drafts/d1/reset", expect.objectContaining({ method: "POST" }));
    expect(lastBody()).toEqual({ force: true });
  });

  it("draft reset shows the server's photo 409", async () => {
    mockFetch.mockRejectedValue(new ApiError(409, "Draft hat 2 Fotos und kann nicht zurückgesetzt werden"));
    const { onDone, user } = renderDraft(0);

    await user.click(screen.getByRole("button", { name: "Zurücksetzen" }));

    expect(await screen.findByText(
      "Dieser Draft hat inzwischen 2 Fotos und kann nicht zurückgesetzt werden.",
    )).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Zurücksetzen" })).toBeDisabled();
    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(onDone).not.toHaveBeenCalled();
    expect(lastBody()).toEqual({ force: false });
  });

  it("names the action when the draft reset fails without a server message", async () => {
    mockFetch.mockRejectedValue(new ApiError(502, null));
    const { onDone, user } = renderDraft(0);

    await user.click(screen.getByRole("button", { name: "Zurücksetzen" }));

    expect(await screen.findByText(/^Draft zurücksetzen fehlgeschlagen: /)).toBeInTheDocument();
    expect(onDone).not.toHaveBeenCalled();
  });
});

describe("CubeSwapModal", () => {
  it("cube swap names the exchanged pod", async () => {
    const pod = makePod();
    const draft = makeDraft([pod, makePod({ id: "p2", pod_number: 2, cube_id: "c2", cube_name: "Legacy" })]);
    const onClose = vi.fn();
    const onDone = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <CubeSwapModal tournamentId="t1" draft={draft} pod={pod}
        cubes={[cube("c1", "Vintage"), cube("c2", "Legacy"), cube("c3", "Pauper")]}
        playedCubeIds={new Set(["c3"])} onClose={onClose} onDone={onDone} />,
    );
    const user = userEvent.setup();

    await user.click(screen.getByRole("textbox", { name: "Neuer Cube" }));
    expect(await screen.findByRole("option", { name: "Pauper (schon gespielt)", hidden: true })).toBeInTheDocument();
    expect(screen.queryByRole("option", { name: /Vintage/, hidden: true })).not.toBeInTheDocument();
    await user.click(screen.getByRole("option", { name: "Legacy (Pod 2, wird getauscht)", hidden: true }));

    expect(screen.getByText("Pod 2 bekommt dafür Vintage.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Tauschen" }));

    await waitFor(() => expect(onDone).toHaveBeenCalledTimes(1));
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/drafts/d1/pods/p1", expect.objectContaining({ method: "PATCH" }));
    expect(lastBody()).toEqual({ cube_id: "c2" });
    expect(onClose).toHaveBeenCalled();
  });

  it("names the action when the swap fails without a server message", async () => {
    mockFetch.mockRejectedValue(new ApiError(502, null));
    const pod = makePod();
    const draft = makeDraft([pod]);
    const onDone = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <CubeSwapModal tournamentId="t1" draft={draft} pod={pod}
        cubes={[cube("c1", "Vintage"), cube("c3", "Pauper")]}
        playedCubeIds={new Set()} onClose={vi.fn()} onDone={onDone} />,
    );
    const user = userEvent.setup();

    await user.click(screen.getByRole("textbox", { name: "Neuer Cube" }));
    await user.click(await screen.findByRole("option", { name: "Pauper", hidden: true }));
    await user.click(screen.getByRole("button", { name: "Tauschen" }));

    expect(await screen.findByText(/^Cube tauschen fehlgeschlagen: /)).toBeInTheDocument();
    expect(onDone).not.toHaveBeenCalled();
  });
});

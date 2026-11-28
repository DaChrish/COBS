import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { TournamentDetail, Vote } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { VotePage } from "./VotePage";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const tournament = {
  id: "t1", name: "Cube Night", status: "VOTING", join_code: "X", max_rounds: 3, is_test: true,
  seed: null, player_count: 1, cube_count: 1, players: [],
  cubes: [{
    id: "tc1", cube_id: "c1", cube_name: "Vintage Cube", cube_description: null, cube_image_url: null,
    cube_artist: null, cube_notes: null, max_players: null,
  }],
} as unknown as TournamentDetail;

const initialVotes = [{ tournament_cube_id: "tc1", vote: "NEUTRAL" }] as unknown as Vote[];

vi.mock("../../hooks/useApi", () => ({
  useApi: (path: string) => ({
    data: path.endsWith("/votes") ? initialVotes : tournament,
    error: null,
    loading: false,
    refetch: vi.fn(),
  }),
}));

const mockFetch = vi.mocked(apiFetch);

beforeEach(() => {
  mockFetch.mockReset();
});

function desiredButton() {
  return screen.getByText(de.vote.desired).closest("button")!;
}

async function voteDesiredAndSave() {
  await userEvent.click(desiredButton());
  await userEvent.click(screen.getByRole("button", { name: de.vote.saveVotes }));
}

function sentVotes(call: number) {
  return JSON.parse(mockFetch.mock.calls[call][1]!.body as string);
}

describe("VotePage", () => {
  it("shows the server message and keeps the selection when saving fails", async () => {
    mockFetch.mockRejectedValueOnce(new ApiError(400, "Voting ist geschlossen"));
    renderWithProviders(<VotePage />);

    await voteDesiredAndSave();

    expect(await screen.findByRole("alert")).toHaveTextContent("Voting ist geschlossen");
    // The chosen vote is still marked.
    expect(desiredButton().getAttribute("style")).toContain("green-filled");
  });

  it("names the missing connection when the request does not reach the server", async () => {
    mockFetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    renderWithProviders(<VotePage />);

    await voteDesiredAndSave();

    expect(await screen.findByRole("alert")).toHaveTextContent(`${de.vote.saveFailed}: ${de.errors.noConnection}`);
  });

  it("can save again after a failure", async () => {
    mockFetch
      .mockRejectedValueOnce(new ApiError(500, null))
      .mockResolvedValueOnce(undefined);
    renderWithProviders(<VotePage />);

    await voteDesiredAndSave();
    await screen.findByRole("alert");
    await userEvent.click(screen.getByRole("button", { name: de.vote.saveVotes }));

    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(2));
    expect(sentVotes(1)).toEqual(sentVotes(0));
    expect(sentVotes(1)).toEqual({ votes: [{ tournament_cube_id: "tc1", vote: "DESIRED" }] });
  });

  it("the failure notice disappears after a successful save", async () => {
    mockFetch
      .mockRejectedValueOnce(new ApiError(400, "Voting ist geschlossen"))
      .mockResolvedValueOnce(undefined);
    renderWithProviders(<VotePage />);

    await voteDesiredAndSave();
    await screen.findByRole("alert");
    await userEvent.click(screen.getByRole("button", { name: de.vote.saveVotes }));

    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(mockFetch).toHaveBeenCalledTimes(2);
  });
});

import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../api/client";
import type { TournamentDetail } from "../api/types";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { JoinLinkCard } from "./JoinLinkCard";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);

const tournament = {
  id: "t1", name: "Mittwoch", status: "SETUP", join_code: "X", max_rounds: 1, is_test: false,
  is_casual: true, seed: null, player_count: 0, cube_count: 1, players: [], cubes: [],
} as unknown as TournamentDetail;

const link = (token: string) => `${window.location.origin}/join/${token}`;

beforeEach(() => {
  mockFetch.mockReset();
  mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === "/tournaments/t1/join-link" && !init?.method) return { join_token: "tok1" } as never;
    if (path === "/tournaments/t1/join-link/rotate" && init?.method === "POST") {
      return { join_token: "tok2" } as never;
    }
    throw new Error(`unexpected ${init?.method ?? "GET"} ${path}`);
  });
});

describe("JoinLinkCard", () => {
  it("shows the QR code and the full link", async () => {
    const { container } = renderWithProviders(<JoinLinkCard tournament={tournament} />);

    expect(await screen.findByText(link("tok1"))).toBeInTheDocument();
    expect(screen.getByText(de.joinLink.adminTitle)).toBeInTheDocument();
    const svg = container.querySelector("svg[height='200']");
    expect(svg).not.toBeNull();
    expect(svg).toHaveStyle({ maxWidth: "100%" });
  });

  it("copies the link", async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText");
    renderWithProviders(<JoinLinkCard tournament={tournament} />);
    await screen.findByText(link("tok1"));

    await user.click(screen.getByRole("button", { name: de.joinLink.copy }));

    expect(writeText).toHaveBeenCalledWith(link("tok1"));
    expect(await screen.findByRole("button", { name: de.joinLink.copied })).toBeInTheDocument();
  });

  it("rotates after confirming and shows the new link", async () => {
    const user = userEvent.setup();
    renderWithProviders(<JoinLinkCard tournament={tournament} />);
    await screen.findByText(link("tok1"));

    await user.click(screen.getByRole("button", { name: de.joinLink.rotate }));
    const dialog = await screen.findByRole("dialog", { name: de.joinLink.rotateTitle });
    expect(within(dialog).getByText(de.joinLink.rotateText)).toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalledWith("/tournaments/t1/join-link/rotate", expect.anything());

    await user.click(within(dialog).getByRole("button", { name: de.joinLink.rotate }));

    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/join-link/rotate", { method: "POST" });
    expect(await screen.findByText(link("tok2"))).toBeInTheDocument();
    expect(screen.queryByText(link("tok1"))).not.toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("shows a failed rotation in the dialog and keeps the old link", async () => {
    const user = userEvent.setup();
    renderWithProviders(<JoinLinkCard tournament={tournament} />);
    await screen.findByText(link("tok1"));
    mockFetch.mockRejectedValueOnce(new TypeError("Failed to fetch"));

    await user.click(screen.getByRole("button", { name: de.joinLink.rotate }));
    const dialog = await screen.findByRole("dialog", { name: de.joinLink.rotateTitle });
    await user.click(within(dialog).getByRole("button", { name: de.joinLink.rotate }));

    expect(await within(dialog).findByText(new RegExp(`^${de.joinLink.rotateFailed}: `))).toBeInTheDocument();
    expect(screen.getByText(link("tok1"))).toBeInTheDocument();
  });

  it("shows nothing to scan when finished", async () => {
    const { container } = renderWithProviders(
      <JoinLinkCard tournament={{ ...tournament, status: "FINISHED" }} />,
    );

    expect(screen.getByText(de.joinLink.adminFinished)).toBeInTheDocument();
    expect(container.querySelector("svg")).toBeNull();
    expect(screen.queryByRole("button", { name: de.joinLink.copy })).not.toBeInTheDocument();
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("shows a failed load", async () => {
    mockFetch.mockRejectedValueOnce(new ApiError(503, null));
    renderWithProviders(<JoinLinkCard tournament={tournament} />);

    expect(await screen.findByRole("alert")).toHaveTextContent(new RegExp(`^${de.joinLink.loadFailed}: `));
    expect(screen.queryByRole("button", { name: de.joinLink.copy })).not.toBeInTheDocument();
  });
});

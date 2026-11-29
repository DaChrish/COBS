import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../api/client";
import type { Cube } from "../api/types";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { CubeDirectoryPage } from "./CubeDirectoryPage";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
const mockFetch = vi.mocked(apiFetch);

const VINTAGE: Cube = {
  id: "c1", cubecobra_id: null, name: "Vintage", description: "", notes: "",
  image_url: null, artist: null, max_players: null,
  owner: { id: "u1", username: "anna" },
};
const PAUPER: Cube = { ...VINTAGE, id: "c2", name: "Pauper", owner: null };

beforeEach(() => {
  vi.useFakeTimers();
  mockFetch.mockReset();
  mockFetch.mockImplementation((async (path: string) => {
    if (path === "/cubes") return [PAUPER, VINTAGE];
    if (path.startsWith("/cubes?q=")) return [VINTAGE];
    throw new Error(`unexpected ${path}`);
  }) as never);
});

afterEach(() => {
  vi.useRealTimers();
});

async function settle() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

describe("CubeDirectoryPage", () => {
  it("searches after a pause", async () => {
    renderWithProviders(<CubeDirectoryPage />);
    await settle();
    expect(screen.getByText("Pauper")).toBeInTheDocument();

    fireEvent.change(screen.getByRole("textbox", { name: de.cubes.search }), { target: { value: "vin" } });
    await settle();
    expect(mockFetch).not.toHaveBeenCalledWith("/cubes?q=vin");

    await act(async () => {
      await vi.advanceTimersByTimeAsync(300);
    });
    expect(mockFetch).toHaveBeenCalledWith("/cubes?q=vin");
    expect(screen.queryByText("Pauper")).toBeNull();
    expect(screen.getByText("Vintage")).toBeInTheDocument();
  });

  it("links to the cube page", async () => {
    renderWithProviders(<CubeDirectoryPage />);
    await settle();
    expect(screen.getByRole("link", { name: /Vintage/ })).toHaveAttribute("href", "/cubes/c1");
    expect(screen.getByText("Besitzer: anna")).toBeInTheDocument();
  });
});

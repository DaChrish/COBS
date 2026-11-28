import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { Cube } from "../../api/types";
import { renderWithProviders } from "../../test/render";
import { AdminCubes } from "./AdminCubes";

const htmlName = "<img src=x onerror=alert(1)>";
const cubes: Cube[] = [{
  id: "c1", cubecobra_id: null, name: htmlName, description: "", notes: "",
  image_url: null, artist: null, max_players: null,
}];

vi.mock("../../hooks/useApi", () => ({
  useApi: () => ({ data: cubes, error: null, loading: false, refetch: vi.fn() }),
}));

describe("AdminCubes", () => {
  it("renders a cube name containing HTML as text in the delete dialog", async () => {
    renderWithProviders(<AdminCubes />);

    const row = screen.getByText(htmlName).closest("tr")!;
    const buttons = within(row).getAllByRole("button");
    await userEvent.click(buttons[buttons.length - 1]);

    const dialog = await screen.findByRole("dialog");
    expect(document.querySelector('img[src="x"]')).toBeNull();
    // The translation's <strong> still makes the name bold.
    expect(within(dialog).getByText(htmlName).tagName).toBe("STRONG");
  });
});

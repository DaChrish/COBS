import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../../api/client";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { AdminOverview } from "./AdminOverview";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));
vi.mock("../../hooks/useApi", () => ({
  useApi: () => ({ data: [], error: null, loading: false, refetch: vi.fn() }),
}));

const mockFetch = vi.mocked(apiFetch);

beforeEach(() => {
  mockFetch.mockReset();
  mockFetch.mockResolvedValue({ id: "t1" } as never);
});

async function createWithName(name: string) {
  const user = userEvent.setup();
  renderWithProviders(<AdminOverview />);
  await user.click(screen.getByRole("button", { name: de.admin.newTournament }));
  const dialog = await screen.findByRole("dialog");
  const input = within(dialog).getByLabelText(de.common.name);
  await user.type(input, name);
  await user.click(within(dialog).getByRole("button", { name: de.common.create }));
  return input;
}

function sentName() {
  const [path, init] = mockFetch.mock.calls[0];
  expect(path).toBe("/tournaments");
  return JSON.parse(String(init?.body)).name;
}

describe("AdminOverview", () => {
  it("sends the trimmed tournament name", async () => {
    const input = await createWithName("  Mittwoch  ");

    expect(input).toHaveAttribute("maxlength", "200");
    expect(sentName()).toBe("Mittwoch");
  });

  it("falls back to the default name for a name made of spaces", async () => {
    await createWithName("   ");

    expect(sentName()).toBe("Neues Turnier");
  });
});

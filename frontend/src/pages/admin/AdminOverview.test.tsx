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
  useApi: (path: string) => ({
    data: path === "/cubes" ? [{ id: "c1", name: "Vintage" }, { id: "c2", name: "Pauper" }] : [],
    error: null,
    loading: false,
    refetch: vi.fn(),
  }),
}));

// Phone width or not; the create dialog follows it.
let mobile = false;
vi.mock("../../hooks/useIsMobile", () => ({ useIsMobile: () => mobile }));

const mockFetch = vi.mocked(apiFetch);

beforeEach(() => {
  mobile = false;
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
  it.each([true, false])("the create dialog is full screen only on a phone (mobile: %s)", async (isMobile) => {
    mobile = isMobile;
    const user = userEvent.setup();
    renderWithProviders(<AdminOverview />);
    await user.click(screen.getByRole("button", { name: de.admin.newTournament }));

    const dialog = await screen.findByRole("dialog");
    expect(dialog.hasAttribute("data-full-screen")).toBe(isMobile);
  });

  it("sends the trimmed tournament name", async () => {
    const input = await createWithName("  Mittwoch  ");

    expect(input).toHaveAttribute("maxlength", "200");
    expect(sentName()).toBe("Mittwoch");
  });

  it("falls back to the default name for a name made of spaces", async () => {
    await createWithName("   ");

    expect(sentName()).toBe("Neues Turnier");
  });

  it("creates a casual tournament with one cube", async () => {
    const user = userEvent.setup();
    renderWithProviders(<AdminOverview />);
    await user.click(screen.getByRole("button", { name: de.admin.newTournament }));
    const dialog = await screen.findByRole("dialog");
    await user.type(within(dialog).getByLabelText(de.common.name), "Mittwoch");

    await user.click(within(dialog).getByRole("switch", { name: de.admin.casual }));
    expect(within(dialog).getByLabelText(de.admin.maxDrafts)).toHaveValue("1");
    // Without a cube the tournament cannot be created.
    expect(within(dialog).getByRole("button", { name: de.common.create })).toBeDisabled();

    await user.click(within(dialog).getByRole("textbox", { name: de.admin.casualCube }));
    await user.click(await screen.findByRole("option", { name: "Vintage", hidden: true }));
    await user.click(within(dialog).getByRole("button", { name: de.common.create }));

    const [path, init] = mockFetch.mock.calls[0];
    expect(path).toBe("/tournaments");
    expect(JSON.parse(String(init?.body))).toEqual({
      name: "Mittwoch", max_rounds: 1, cube_ids: ["c1"], is_casual: true,
    });
  });

  it("sends a normal tournament without the casual flag set", async () => {
    await createWithName("Normal");

    const body = JSON.parse(String(mockFetch.mock.calls[0][1]?.body));
    expect(body.is_casual).toBe(false);
    expect(body.max_rounds).toBe(3);
  });
});

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../../api/client";
import type { Area, Tournament } from "../../api/types";
import type { AuthUser } from "../../hooks/useAuth";
import de from "../../i18n/de.json";
import { makeAuthUser } from "../../test/authUser";
import { renderWithProviders } from "../../test/render";
import { AdminOverview } from "./AdminOverview";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));
const mockNavigate = vi.fn();
vi.mock("react-router-dom", async (importOriginal) => {
  const actual = await importOriginal<typeof import("react-router-dom")>();
  return { ...actual, useNavigate: () => mockNavigate };
});
const AREA_BERLIN: Area = { id: "a1", name: "Berlin", is_default: true, tournament_count: 1, my_role: "TO" };
const AREA_HAMBURG: Area = { id: "a2", name: "Hamburg", is_default: false, tournament_count: 0, my_role: null };
const TOURNAMENT = {
  id: "t1", name: "Mittwochsdraft", status: "SETUP", join_code: "ABC", max_rounds: 3, is_test: false,
  is_casual: false, seed: null, player_count: 4, cube_count: 1, area_id: "a1", area_name: "Berlin",
} as Tournament;

/** What GET /areas answers; null paths (not requested) are recorded too. */
let areas: Area[];
const requested: (string | null)[] = [];
vi.mock("../../hooks/useApi", () => ({
  useApi: (path: string | null) => {
    requested.push(path);
    return {
      data: path === "/cubes" ? [{ id: "c1", name: "Vintage" }, { id: "c2", name: "Pauper" }]
        : path === "/areas" ? areas
        : path === "/tournaments" ? [TOURNAMENT]
        : path === null ? null : [],
      error: null,
      loading: false,
      refetch: vi.fn(),
    };
  },
}));

/** A TO of Berlin by default: may create tournaments, is no sysadmin. */
let authUser: AuthUser;
vi.mock("../../hooks/useAuth", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../hooks/useAuth")>();
  return { ...actual, useAuth: () => ({ user: authUser }) };
});
const TO = makeAuthUser({
  is_staff: true, can_create_tournaments: true,
  area_roles: [{ area_id: "a1", area_name: "Berlin", role: "TO" }],
});

// Phone width or not; the create dialog follows it.
let mobile = false;
vi.mock("../../hooks/useIsMobile", () => ({ useIsMobile: () => mobile }));

const mockFetch = vi.mocked(apiFetch);

beforeEach(() => {
  mobile = false;
  authUser = TO;
  areas = [AREA_BERLIN];
  requested.length = 0;
  mockFetch.mockReset();
  mockNavigate.mockReset();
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
      name: "Mittwoch", max_rounds: 1, cube_ids: ["c1"], is_casual: true, area_id: "a1",
    });
  });

  it("sends a normal tournament without the casual flag set", async () => {
    await createWithName("Normal");

    const body = JSON.parse(String(mockFetch.mock.calls[0][1]?.body));
    expect(body.is_casual).toBe(false);
    expect(body.max_rounds).toBe(3);
  });

  it("shows the area of each tournament", () => {
    renderWithProviders(<AdminOverview />);

    expect(screen.getByRole("columnheader", { name: de.admin.area })).toBeInTheDocument();
    const row = screen.getByText("Mittwochsdraft").closest("tr")!;
    expect(within(row).getByText("Berlin")).toBeInTheDocument();
  });

  it("hides 'Neues Turnier' for a team helper", () => {
    authUser = makeAuthUser({ is_staff: true });
    renderWithProviders(<AdminOverview />);

    expect(screen.queryByRole("button", { name: de.admin.newTournament })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: de.common.cubes })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: de.admin.testTournament })).not.toBeInTheDocument();
    // The optimizer is open to the whole team.
    expect(screen.getByRole("button", { name: de.admin.optimizer })).toBeInTheDocument();
    // Without the right to create, the areas are not loaded.
    expect(requested).not.toContain("/areas");
  });

  it("preselects the only area and sends it", async () => {
    await createWithName("Mittwoch");

    const body = JSON.parse(String(mockFetch.mock.calls[0][1]?.body));
    expect(body.area_id).toBe("a1");
  });

  it("offers a non-sysadmin only areas with an own role", async () => {
    areas = [AREA_BERLIN, AREA_HAMBURG];
    const user = userEvent.setup();
    renderWithProviders(<AdminOverview />);
    await user.click(screen.getByRole("button", { name: de.admin.newTournament }));
    const dialog = await screen.findByRole("dialog");

    // One area left after filtering: preselected.
    expect(within(dialog).getByRole("textbox", { name: de.admin.area })).toHaveValue("Berlin");
    await user.click(within(dialog).getByRole("textbox", { name: de.admin.area }));
    expect(screen.queryByRole("option", { name: "Hamburg", hidden: true })).not.toBeInTheDocument();
  });

  it("lets a sysadmin choose among all areas before creating", async () => {
    authUser = makeAuthUser({ is_sysadmin: true, is_staff: true, can_create_tournaments: true });
    areas = [AREA_BERLIN, AREA_HAMBURG];
    const user = userEvent.setup();
    renderWithProviders(<AdminOverview />);
    await user.click(screen.getByRole("button", { name: de.admin.newTournament }));
    const dialog = await screen.findByRole("dialog");
    const create = within(dialog).getByRole("button", { name: de.common.create });
    // Two areas: nothing preselected, nothing to create yet.
    expect(within(dialog).getByRole("textbox", { name: de.admin.area })).toHaveValue("");
    expect(create).toBeDisabled();

    await user.click(within(dialog).getByRole("textbox", { name: de.admin.area }));
    await user.click(await screen.findByRole("option", { name: "Hamburg", hidden: true }));
    await user.click(create);

    expect(JSON.parse(String(mockFetch.mock.calls[0][1]?.body)).area_id).toBe("a2");
  });

  it("shows 'Bereiche & Rollen' only to leads and sysadmins", async () => {
    const { unmount } = renderWithProviders(<AdminOverview />);
    // A TO runs no area.
    expect(screen.queryByRole("button", { name: de.admin.areas })).not.toBeInTheDocument();
    unmount();

    authUser = makeAuthUser({
      is_staff: true, can_create_tournaments: true,
      area_roles: [{ area_id: "a1", area_name: "Berlin", role: "LEAD" }],
    });
    const second = renderWithProviders(<AdminOverview />);
    expect(screen.getByRole("button", { name: de.admin.areas })).toBeInTheDocument();
    second.unmount();

    authUser = makeAuthUser({ is_sysadmin: true, is_staff: true, can_create_tournaments: true });
    renderWithProviders(<AdminOverview />);
    await userEvent.setup().click(screen.getByRole("button", { name: de.admin.areas }));
    expect(mockNavigate).toHaveBeenCalledWith("/admin/areas");
  });

  it("shows the test tournament button only to sysadmins", () => {
    const { unmount } = renderWithProviders(<AdminOverview />);
    expect(screen.queryByRole("button", { name: de.admin.testTournament })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: de.common.cubes })).toBeInTheDocument();
    unmount();

    authUser = makeAuthUser({ is_sysadmin: true, is_staff: true, can_create_tournaments: true });
    renderWithProviders(<AdminOverview />);
    expect(screen.getByRole("button", { name: de.admin.testTournament })).toBeInTheDocument();
  });
});

import { act, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { Cube } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { notifyError } from "../../utils/notify";
import { AdminCubes } from "./AdminCubes";

const htmlName = "<img src=x onerror=alert(1)>";
const cubes: Cube[] = [{
  id: "c1", cubecobra_id: null, name: htmlName, description: "", notes: "",
  image_url: null, artist: null, max_players: null,
}];

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));
const refetch = vi.fn();
vi.mock("../../hooks/useApi", () => ({
  useApi: () => ({ data: cubes, error: null, loading: false, refetch }),
}));

const mockFetch = vi.mocked(apiFetch);
const mockNotifyError = vi.mocked(notifyError);

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

beforeEach(() => {
  mockFetch.mockReset();
  mockFetch.mockResolvedValue({} as never);
  mockNotifyError.mockReset();
  refetch.mockReset();
  refetch.mockResolvedValue(null);
});

/** The row's action buttons: edit, then delete (the cube has no notes and no CubeCobra id). */
function rowButtons() {
  const row = screen.getByText(htmlName).closest("tr")!;
  const buttons = within(row).getAllByRole("button");
  return { edit: buttons[buttons.length - 2], remove: buttons[buttons.length - 1] };
}

async function openEdit() {
  const user = userEvent.setup();
  renderWithProviders(<AdminCubes />);
  await user.click(rowButtons().edit);
  const dialog = await screen.findByRole("dialog");
  return {
    user,
    dialog,
    name: within(dialog).getByLabelText(de.common.name),
    save: within(dialog).getByRole("button", { name: de.common.save }),
  };
}

async function openDelete() {
  const user = userEvent.setup();
  renderWithProviders(<AdminCubes />);
  await user.click(rowButtons().remove);
  const dialog = await screen.findByRole("dialog");
  return { user, dialog, confirm: within(dialog).getByRole("button", { name: de.common.delete }) };
}

describe("AdminCubes", () => {
  it("renders a cube name containing HTML as text in the delete dialog", async () => {
    const { dialog } = await openDelete();

    expect(document.querySelector('img[src="x"]')).toBeNull();
    // The translation's <strong> still makes the name bold.
    expect(within(dialog).getByText(htmlName).tagName).toBe("STRONG");
  });

  it("sends the trimmed cube name", async () => {
    const { user, name, save } = await openEdit();
    expect(name).toHaveAttribute("maxlength", "100");

    await user.clear(name);
    await user.type(name, "  Vintage  ");
    await user.click(save);

    expect(mockFetch).toHaveBeenCalledTimes(1);
    const [path, init] = mockFetch.mock.calls[0];
    expect(path).toBe("/cubes/c1");
    expect(JSON.parse(String(init?.body)).name).toBe("Vintage");
  });

  it("disables save for a name made of spaces", async () => {
    const { user, name, save } = await openEdit();

    await user.clear(name);
    await user.type(name, "   ");

    expect(save).toBeDisabled();
  });

  it("does not accept a max_players value below 1", async () => {
    const { user, dialog, save } = await openEdit();
    const maxPlayers = within(dialog).getByLabelText(de.adminCubes.maxPlayers);

    await user.type(maxPlayers, "-3");
    await user.tab();
    expect(maxPlayers).toHaveValue("1");

    await user.clear(maxPlayers);
    await user.type(maxPlayers, "0");
    await user.tab();
    expect(maxPlayers).toHaveValue("1");

    await user.click(save);
    expect(JSON.parse(String(mockFetch.mock.calls[0][1]?.body)).max_players).toBe(1);
  });

  it("shows the server message when saving a cube fails", async () => {
    const { user, dialog, name, save } = await openEdit();
    await user.clear(name);
    await user.type(name, "Vintage");

    const patch = deferred<unknown>();
    mockFetch.mockReturnValueOnce(patch.promise as never);
    await user.click(save);
    expect(save).toBeDisabled();
    await user.click(save);
    expect(mockFetch).toHaveBeenCalledTimes(1);

    await act(async () => patch.reject(new ApiError(400, "Cube-Name ist zu lang")));

    expect(mockNotifyError).toHaveBeenCalledWith("Cube-Name ist zu lang");
    // The dialog stays open with the input, ready for another try.
    expect(dialog).toBeInTheDocument();
    expect(name).toHaveValue("Vintage");
    expect(save).toBeEnabled();
  });

  it("shows the server message when deleting a cube fails", async () => {
    const { user, dialog, confirm } = await openDelete();

    const del = deferred<unknown>();
    mockFetch.mockReturnValueOnce(del.promise as never);
    await user.click(confirm);
    expect(confirm).toBeDisabled();
    await user.click(confirm);
    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(mockFetch).toHaveBeenCalledWith("/cubes/c1", { method: "DELETE" });

    await act(async () => del.reject(new ApiError(409, "Cube wird in einem Turnier verwendet")));

    expect(mockNotifyError).toHaveBeenCalledWith("Cube wird in einem Turnier verwendet");
    expect(dialog).toBeInTheDocument();
    expect(confirm).toBeEnabled();
    expect(refetch).not.toHaveBeenCalled();
  });

  it("closes the delete dialog once the list is reloaded", async () => {
    const { user, confirm } = await openDelete();

    const reload = deferred<string | null>();
    refetch.mockReturnValueOnce(reload.promise);
    await user.click(confirm);
    expect(refetch).toHaveBeenCalledTimes(1);
    expect(confirm).toBeDisabled();

    await act(async () => reload.resolve(null));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });
});

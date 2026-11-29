import { act, fireEvent, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { UserSummary } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { notifyError } from "../../utils/notify";
import { UserPicker } from "./UserPicker";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));

const mockFetch = vi.mocked(apiFetch);
const mockNotifyError = vi.mocked(notifyError);

const USERS: UserSummary[] = [
  { id: "u2", username: "maxi", first_name: "Max", last_name: "Muster" },
  // A helper's search: the server leaves the names out.
  { id: "u3", username: "marta", first_name: null, last_name: null },
];

beforeEach(() => {
  vi.useFakeTimers();
  mockFetch.mockReset();
  mockNotifyError.mockReset();
  mockFetch.mockResolvedValue(USERS as never);
});

function renderPicker(props: Partial<Parameters<typeof UserPicker>[0]> = {}) {
  const onPick = vi.fn();
  renderWithProviders(<UserPicker label="Person" onPick={onPick} {...props} />);
  return { onPick, input: screen.getByRole("textbox", { name: "Person" }) };
}

/** Types into the search and lets the pause pass, so a search may start and settle. */
async function search(input: HTMLElement, text: string) {
  fireEvent.focus(input);
  fireEvent.click(input);
  fireEvent.change(input, { target: { value: text } });
  await act(async () => {
    vi.advanceTimersByTime(300);
  });
}

describe("UserPicker", () => {
  it("does not search below two characters", async () => {
    const { input } = renderPicker();
    await search(input, "m");
    await search(input, " m ");

    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("searches after a pause and lists name and username", async () => {
    const { input, onPick } = renderPicker();
    fireEvent.focus(input);
    fireEvent.click(input);
    fireEvent.change(input, { target: { value: "ma" } });
    await act(async () => {
      vi.advanceTimersByTime(200);
    });
    // Still typing: no request yet.
    expect(mockFetch).not.toHaveBeenCalled();

    await act(async () => {
      vi.advanceTimersByTime(100);
    });
    expect(mockFetch).toHaveBeenCalledTimes(1);
    expect(mockFetch).toHaveBeenCalledWith("/users?q=ma");
    expect(screen.getByRole("option", { name: "maxi (Max Muster)", hidden: true })).toBeInTheDocument();
    // Without names only the username.
    expect(screen.getByRole("option", { name: "marta", hidden: true })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("option", { name: "maxi (Max Muster)", hidden: true }));
    expect(onPick).toHaveBeenCalledWith(USERS[0]);
  });

  it("leaves out excluded users", async () => {
    const { input } = renderPicker({ excludeIds: ["u2"] });
    await search(input, "ma");

    expect(screen.queryByRole("option", { name: "maxi (Max Muster)", hidden: true })).not.toBeInTheDocument();
    expect(screen.getByRole("option", { name: "marta", hidden: true })).toBeInTheDocument();
  });

  it("sends the trimmed search encoded", async () => {
    const { input } = renderPicker();
    await search(input, "  a&b ");

    expect(mockFetch).toHaveBeenCalledWith("/users?q=a%26b");
  });

  it("reports a failed search", async () => {
    mockFetch.mockRejectedValue(new ApiError(503, null));
    const { input } = renderPicker();
    await search(input, "ma");

    expect(mockNotifyError).toHaveBeenCalledWith(
      `${de.userPicker.searchFailed}: ${de.errors.serverUnavailable}`,
    );
  });
});

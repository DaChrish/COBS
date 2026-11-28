import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../api/client";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { JoinPage } from "./JoinPage";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

let authUser: { id: string; username: string; is_admin: boolean } | null = null;
const setToken = vi.fn();
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ user: authUser, setToken }),
}));

const mockFetch = vi.mocked(apiFetch);
const htmlName = "<img src=x onerror=alert(1)>";

beforeEach(() => {
  authUser = null;
  mockFetch.mockReset();
  setToken.mockReset();
});

async function fillAnonymousForm(username: string, password: string) {
  await userEvent.type(screen.getByLabelText(de.join.joinCode, { exact: false }), "abcd1234");
  await userEvent.type(screen.getByLabelText(de.join.username, { exact: false }), username);
  await userEvent.type(screen.getByLabelText(de.join.password, { exact: false }), password);
  await userEvent.click(screen.getByRole("button", { name: de.join.joinButton }));
}

describe("JoinPage", () => {
  it("renders a username containing HTML as text", () => {
    authUser = { id: "u1", username: htmlName, is_admin: false };
    renderWithProviders(<JoinPage />);

    expect(document.querySelector('img[src="x"]')).toBeNull();
    const name = screen.getByText(htmlName);
    // The translation's <strong> still makes the name bold.
    expect(name.tagName).toBe("STRONG");
    expect(name.parentElement).toHaveTextContent(`Angemeldet als ${htmlName}`);
  });

  it("sends the username exactly as typed", async () => {
    mockFetch.mockResolvedValueOnce({ access_token: "tok" });
    renderWithProviders(<JoinPage />);

    await fillAnonymousForm(" Max ", "geheim");

    await waitFor(() => expect(mockFetch).toHaveBeenCalledWith("/tournaments/join", expect.anything()));
    const body = JSON.parse(mockFetch.mock.calls[0][1]!.body as string);
    expect(body).toEqual({ join_code: "ABCD1234", username: " Max ", password: "geheim" });
    expect(setToken).toHaveBeenCalledWith("tok");
  });

  it("shows the server message with the form's field label when the input is rejected", async () => {
    mockFetch.mockRejectedValueOnce(new ApiError(422, "password: mindestens 8 Zeichen"));
    renderWithProviders(<JoinPage />);

    await fillAnonymousForm("Neu", "kurz");

    expect(await screen.findByText("Passwort: mindestens 8 Zeichen")).toBeInTheDocument();
    expect(setToken).not.toHaveBeenCalled();
  });

  it("says below the password that only new accounts need 8 characters", () => {
    renderWithProviders(<JoinPage />);
    const hint = screen.getByText(de.join.passwordDescription);
    expect(hint).toHaveTextContent("mindestens 8 Zeichen");
    expect(hint).toHaveTextContent("bisheriges Passwort");
    // It is the password field's description.
    const field = screen.getByLabelText(de.join.password, { exact: false });
    expect(field.getAttribute("aria-describedby")).toContain(hint.id);
  });

  it("limits the username but not the password length", () => {
    // Existing accounts may have shorter passwords and must still be able to join.
    renderWithProviders(<JoinPage />);
    expect(screen.getByLabelText(de.join.username, { exact: false })).toHaveAttribute("maxlength", "50");
    expect(screen.getByLabelText(de.join.password, { exact: false })).not.toHaveAttribute("minlength");
  });
});

import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../api/client";
import type { Cube } from "../api/types";
import type { AuthUser } from "../hooks/useAuth";
import de from "../i18n/de.json";
import { makeAuthUser } from "../test/authUser";
import { renderWithProviders } from "../test/render";
import { AccountPage } from "./AccountPage";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);

let authUser: AuthUser | null = makeAuthUser();
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ user: authUser }),
}));

const VINTAGE: Cube = {
  id: "c1", cubecobra_id: null, name: "Vintage", description: "", notes: "",
  image_url: null, artist: null, max_players: null,
  owner: { id: "u1", username: "max" },
};

/** Answers GET /cubes?owner_id=…; the password change gets `passwordAnswer`. */
let myCubes: Cube[];
let passwordAnswer: unknown;

function passwordCalls() {
  return mockFetch.mock.calls.filter(([path]) => path === "/auth/change-password");
}

beforeEach(() => {
  authUser = makeAuthUser();
  myCubes = [];
  passwordAnswer = { ok: true };
  mockFetch.mockReset();
  mockFetch.mockImplementation((async (path: string) => {
    if (path.startsWith("/cubes?owner_id=")) return myCubes;
    if (path === "/auth/change-password") {
      if (passwordAnswer instanceof Error) throw passwordAnswer;
      return passwordAnswer;
    }
    throw new Error(`unexpected ${path}`);
  }) as never);
});

async function fillNewPassword(password: string) {
  await userEvent.type(screen.getByLabelText(de.account.newPassword, { exact: false }), password);
  await userEvent.type(screen.getByLabelText(de.account.confirm, { exact: false }), password);
}

function submit() {
  return userEvent.click(screen.getByRole("button", { name: de.account.changePassword }));
}

describe("AccountPage", () => {
  it("sends current and new password", async () => {
    renderWithProviders(<AccountPage />);

    await userEvent.type(screen.getByLabelText(de.account.currentPassword, { exact: false }), "altes-pw");
    await fillNewPassword("neues-passwort");
    await submit();

    expect(await screen.findByText(de.account.passwordChanged)).toBeInTheDocument();
    expect(passwordCalls()).toHaveLength(1);
    const [path, options] = passwordCalls()[0];
    expect(path).toBe("/auth/change-password");
    expect(options!.method).toBe("POST");
    expect(JSON.parse(options!.body as string)).toEqual({
      current_password: "altes-pw",
      new_password: "neues-passwort",
    });
  });

  it("hides the current password field while impersonating", async () => {
    localStorage.setItem("admin_token", "admin");
    renderWithProviders(<AccountPage />);

    expect(screen.queryByLabelText(de.account.currentPassword, { exact: false })).not.toBeInTheDocument();
    await fillNewPassword("neues-passwort");
    await submit();

    await waitFor(() => expect(passwordCalls()).toHaveLength(1));
    expect(JSON.parse(passwordCalls()[0][1]!.body as string)).toEqual({ new_password: "neues-passwort" });
  });

  it("shows the server message when the current password is wrong", async () => {
    passwordAnswer = new ApiError(400, "Aktuelles Passwort ist falsch");
    renderWithProviders(<AccountPage />);

    await userEvent.type(screen.getByLabelText(de.account.currentPassword, { exact: false }), "falsch");
    await fillNewPassword("neues-passwort");
    await submit();

    expect(await screen.findByText("Aktuelles Passwort ist falsch")).toBeInTheDocument();
    expect(screen.queryByText(de.account.passwordChanged)).not.toBeInTheDocument();
  });

  it("rejects a new password shorter than 8 characters before sending", async () => {
    renderWithProviders(<AccountPage />);

    await userEvent.type(screen.getByLabelText(de.account.currentPassword, { exact: false }), "altes-pw");
    await fillNewPassword("1234567");
    await submit();

    expect(await screen.findByText(de.account.passwordTooShort)).toBeInTheDocument();
    expect(passwordCalls()).toHaveLength(0);
  });

  it("lists my cubes when I own some", async () => {
    myCubes = [VINTAGE];
    renderWithProviders(<AccountPage />);

    const link = await screen.findByRole("link", { name: /Vintage/ });
    expect(link).toHaveAttribute("href", "/cubes/c1");
    expect(screen.getByRole("heading", { name: de.account.myCubes })).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith("/cubes?owner_id=u1");
  });

  it("hides the section without cubes", async () => {
    renderWithProviders(<AccountPage />);

    await waitFor(() => expect(mockFetch).toHaveBeenCalledWith("/cubes?owner_id=u1"));
    // Let the (empty) answer land before checking that nothing appears.
    await act(async () => {});
    expect(screen.queryByRole("heading", { name: de.account.myCubes })).toBeNull();
  });
});

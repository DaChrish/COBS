import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../api/client";
import type { AuthUser } from "../hooks/useAuth";
import de from "../i18n/de.json";
import { makeAuthUser } from "../test/authUser";
import { renderWithProviders } from "../test/render";
import { ProfilePrompt } from "./ProfilePrompt";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
const mockFetch = vi.mocked(apiFetch);

let authUser: AuthUser | null = null;
const refreshUser = vi.fn();
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ user: authUser, refreshUser }),
}));

const incomplete = () => makeAuthUser({ first_name: null, last_name: null, profile_complete: false });

beforeEach(() => {
  sessionStorage.clear();
  mockFetch.mockReset();
  refreshUser.mockReset();
  authUser = null;
});

describe("ProfilePrompt", () => {
  it("asks for names when the profile is incomplete", async () => {
    authUser = incomplete();
    renderWithProviders(<ProfilePrompt />);
    expect(await screen.findByText(de.profile.title)).toBeInTheDocument();
    expect(screen.getByLabelText(de.profile.firstName, { exact: false })).toHaveAttribute("maxlength", "100");
    expect(screen.getByLabelText(de.profile.lastName, { exact: false })).toHaveAttribute("maxlength", "100");
  });

  it("stays away for a complete profile", () => {
    authUser = makeAuthUser();
    renderWithProviders(<ProfilePrompt />);
    expect(screen.queryByText(de.profile.title)).toBeNull();
  });

  it("saves trimmed names and refreshes the user", async () => {
    authUser = incomplete();
    mockFetch.mockResolvedValueOnce(makeAuthUser());
    refreshUser.mockImplementation(async () => { authUser = makeAuthUser(); });
    renderWithProviders(<ProfilePrompt />);

    await userEvent.type(await screen.findByLabelText(de.profile.firstName, { exact: false }), "  Max ");
    await userEvent.type(screen.getByLabelText(de.profile.lastName, { exact: false }), " Muster  ");
    await userEvent.click(screen.getByRole("button", { name: de.common.save }));

    await waitFor(() => expect(refreshUser).toHaveBeenCalledTimes(1));
    expect(mockFetch).toHaveBeenCalledTimes(1);
    const [path, init] = mockFetch.mock.calls[0];
    expect(path).toBe("/auth/profile");
    expect(init!.method).toBe("PUT");
    expect(JSON.parse(init!.body as string)).toEqual({ first_name: "Max", last_name: "Muster" });
  });

  it("'Später' closes it for this session", async () => {
    authUser = incomplete();
    renderWithProviders(<ProfilePrompt />);

    await userEvent.click(await screen.findByRole("button", { name: de.profile.later }));

    expect(sessionStorage.getItem("profilePromptDismissed")).toBe("1");
    await waitFor(() => expect(screen.queryByText(de.profile.title)).toBeNull());
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("stays closed once dismissed in this session", () => {
    sessionStorage.setItem("profilePromptDismissed", "1");
    authUser = incomplete();
    renderWithProviders(<ProfilePrompt />);
    expect(screen.queryByText(de.profile.title)).toBeNull();
  });

  it("never asks a guest", () => {
    // The server reports a guest's profile as complete; the dialog does not rely on that alone.
    authUser = makeAuthUser({
      is_guest: true, guest_tournament_id: "t1", first_name: null, last_name: null, profile_complete: false,
    });
    renderWithProviders(<ProfilePrompt />);
    expect(screen.queryByText(de.profile.title)).toBeNull();
  });

  it("never asks a visitor without login", () => {
    renderWithProviders(<ProfilePrompt />);
    expect(screen.queryByText(de.profile.title)).toBeNull();
  });

  it("shows a failed save in the dialog", async () => {
    authUser = incomplete();
    mockFetch.mockRejectedValueOnce(new ApiError(422, "first_name: String should have at least 1 character"));
    renderWithProviders(<ProfilePrompt />);

    await userEvent.type(await screen.findByLabelText(de.profile.firstName, { exact: false }), "Max");
    await userEvent.type(screen.getByLabelText(de.profile.lastName, { exact: false }), "Muster");
    await userEvent.click(screen.getByRole("button", { name: de.common.save }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Vorname: mindestens 1 Zeichen");
    expect(screen.getByText(de.profile.title)).toBeInTheDocument();
    expect(refreshUser).not.toHaveBeenCalled();
  });
});

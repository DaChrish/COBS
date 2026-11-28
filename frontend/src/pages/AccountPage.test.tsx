import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../api/client";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { AccountPage } from "./AccountPage";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);

beforeEach(() => {
  mockFetch.mockReset();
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
    mockFetch.mockResolvedValueOnce({ ok: true });
    renderWithProviders(<AccountPage />);

    await userEvent.type(screen.getByLabelText(de.account.currentPassword, { exact: false }), "altes-pw");
    await fillNewPassword("neues-passwort");
    await submit();

    expect(await screen.findByText(de.account.passwordChanged)).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledTimes(1);
    const [path, options] = mockFetch.mock.calls[0];
    expect(path).toBe("/auth/change-password");
    expect(options!.method).toBe("POST");
    expect(JSON.parse(options!.body as string)).toEqual({
      current_password: "altes-pw",
      new_password: "neues-passwort",
    });
  });

  it("hides the current password field while impersonating", async () => {
    localStorage.setItem("admin_token", "admin");
    mockFetch.mockResolvedValueOnce({ ok: true });
    renderWithProviders(<AccountPage />);

    expect(screen.queryByLabelText(de.account.currentPassword, { exact: false })).not.toBeInTheDocument();
    await fillNewPassword("neues-passwort");
    await submit();

    await waitFor(() => expect(mockFetch).toHaveBeenCalledTimes(1));
    expect(JSON.parse(mockFetch.mock.calls[0][1]!.body as string)).toEqual({ new_password: "neues-passwort" });
  });

  it("shows the server message when the current password is wrong", async () => {
    mockFetch.mockRejectedValueOnce(new ApiError(400, "Aktuelles Passwort ist falsch"));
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
    expect(mockFetch).not.toHaveBeenCalled();
  });
});

import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { apiFetch } from "../api/client";
import de from "../i18n/de.json";
import { AuthProvider } from "../hooks/useAuth";
import { makeAuthUser } from "../test/authUser";
import { renderWithProviders } from "../test/render";
import { LoginPage } from "./LoginPage";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);

function renderPage() {
  return renderWithProviders(
    <AuthProvider>
      <LoginPage />
    </AuthProvider>
  );
}

describe("LoginPage", () => {
  it("sends the username exactly as typed", async () => {
    mockFetch.mockReset();
    mockFetch
      .mockResolvedValueOnce({ access_token: "tok" })
      .mockResolvedValueOnce(makeAuthUser({ username: "Max" }));
    renderPage();

    await userEvent.type(screen.getByLabelText(de.login.username, { exact: false }), " Max ");
    await userEvent.type(screen.getByLabelText(de.login.password, { exact: false }), "geheim");
    await userEvent.click(screen.getByRole("button", { name: de.login.loginButton }));

    await waitFor(() => expect(mockFetch).toHaveBeenCalledWith("/auth/login", expect.anything()));
    const body = JSON.parse(mockFetch.mock.calls[0][1]!.body as string);
    expect(body).toEqual({ username: " Max ", password: "geheim" });
  });

  it("tells guests to scan the link again", () => {
    renderPage();
    expect(screen.getByText(
      "Gast in einer Casual-Runde? Scanne den Beitritts-Link erneut und wähle deinen Namen."
    )).toBeInTheDocument();
  });

  it("limits the username to 50 characters", () => {
    renderPage();
    expect(screen.getByLabelText(de.login.username, { exact: false })).toHaveAttribute("maxlength", "50");
  });
});

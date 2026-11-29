import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { AuthProvider } from "../hooks/useAuth";
import { makeAuthUser } from "../test/authUser";
import { AuthGuard } from "./AuthGuard";

describe("AuthGuard", () => {
  it("offers a retry instead of the login page when /auth/me is unreachable", async () => {
    localStorage.setItem("token", "abc");
    const user = makeAuthUser();
    vi.stubGlobal("fetch", vi.fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(new Response(JSON.stringify(user), { status: 200 })));
    renderWithProviders(
      <AuthProvider>
        <AuthGuard><p>secret</p></AuthGuard>
      </AuthProvider>
    );

    expect(await screen.findByText(de.auth.connectionFailed)).toBeInTheDocument();
    expect(screen.queryByText("secret")).not.toBeInTheDocument();
    expect(localStorage.getItem("token")).toBe("abc");

    await userEvent.click(screen.getByRole("button", { name: de.auth.retry }));
    expect(await screen.findByText("secret")).toBeInTheDocument();
  });
});

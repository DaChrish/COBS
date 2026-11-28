import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../test/render";
import { ImpersonationBanner } from "./ImpersonationBanner";

const htmlName = "<img src=x onerror=alert(1)>";
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ user: { id: "u1", username: htmlName, is_admin: false }, setToken: vi.fn() }),
}));

describe("ImpersonationBanner", () => {
  it("renders a username containing HTML as text", () => {
    localStorage.setItem("admin_token", "admin");
    renderWithProviders(<ImpersonationBanner />);

    expect(document.querySelector('img[src="x"]')).toBeNull();
    // The translation's <b> still makes the name bold.
    expect(screen.getByText(htmlName).tagName).toBe("B");
  });
});

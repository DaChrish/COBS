import { screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../test/render";
import { ImpersonationBanner } from "./ImpersonationBanner";

// Hoisted with the mock below, which reads it while the module loads.
const { htmlName } = vi.hoisted(() => ({ htmlName: "<img src=x onerror=alert(1)>" }));
vi.mock("../hooks/useAuth", async () => {
  const { makeAuthUser } = await import("../test/authUser");
  const user = makeAuthUser({ id: "u1", username: htmlName });
  return { useAuth: () => ({ user, setToken: vi.fn() }) };
});

describe("ImpersonationBanner", () => {
  it("renders a username containing HTML as text", () => {
    localStorage.setItem("admin_token", "admin");
    renderWithProviders(<ImpersonationBanner />);

    expect(document.querySelector('img[src="x"]')).toBeNull();
    // The translation's <b> still makes the name bold.
    expect(screen.getByText(htmlName).tagName).toBe("B");
  });
});

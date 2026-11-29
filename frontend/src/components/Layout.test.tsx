import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { Layout } from "./Layout";

let authUser: Record<string, unknown> | null = null;
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ user: authUser, logout: vi.fn() }),
}));

// The dropdown may still be fading in (jsdom has no transitions), so items
// are looked up including hidden ones.
async function openMenu(name: string) {
  renderWithProviders(<Layout />);
  await userEvent.click(screen.getByRole("button", { name }));
}

describe("Layout user menu", () => {
  it("offers the account page to an account", async () => {
    authUser = { id: "u1", username: "Chris", is_admin: false, is_guest: false, guest_tournament_id: null };
    await openMenu("Chris");
    expect(await screen.findByRole("menuitem", { name: de.layout.logout, hidden: true })).toBeInTheDocument();
    expect(await screen.findByRole("menuitem", { name: de.layout.account, hidden: true })).toBeInTheDocument();
  });

  it("hides the account page from a guest", async () => {
    authUser = { id: "g1", username: "Anna", is_admin: false, is_guest: true, guest_tournament_id: "t1" };
    await openMenu("Anna");
    expect(await screen.findByRole("menuitem", { name: de.layout.logout, hidden: true })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: de.layout.account, hidden: true })).toBeNull();
  });
});

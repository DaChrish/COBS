import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import de from "../i18n/de.json";
import type { AuthUser } from "../hooks/useAuth";
import { makeAuthUser } from "../test/authUser";
import { renderWithProviders } from "../test/render";
import { Layout } from "./Layout";

let authUser: AuthUser | null = null;
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ user: authUser, logout: vi.fn(), refreshUser: vi.fn() }),
}));

// The dropdown may still be fading in (jsdom has no transitions), so items
// are looked up including hidden ones.
async function openMenu(name: string) {
  renderWithProviders(<Layout />);
  await userEvent.click(screen.getByRole("button", { name }));
}

describe("Layout user menu", () => {
  it("offers the account page to an account", async () => {
    authUser = makeAuthUser({ id: "u1", username: "Chris" });
    await openMenu("Chris");
    expect(await screen.findByRole("menuitem", { name: de.layout.logout, hidden: true })).toBeInTheDocument();
    expect(await screen.findByRole("menuitem", { name: de.layout.account, hidden: true })).toBeInTheDocument();
  });

  it("hides the account page from a guest", async () => {
    authUser = makeAuthUser({ id: "g1", username: "Anna", is_guest: true, guest_tournament_id: "t1" });
    await openMenu("Anna");
    expect(await screen.findByRole("menuitem", { name: de.layout.logout, hidden: true })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: de.layout.account, hidden: true })).toBeNull();
  });

  it("offers the management to staff", async () => {
    authUser = makeAuthUser({ username: "Helfer", is_staff: true });
    await openMenu("Helfer");
    expect(await screen.findByRole("menuitem", { name: de.layout.manage, hidden: true })).toBeInTheDocument();
  });

  it("hides the management from a player", async () => {
    authUser = makeAuthUser({ username: "Spieler" });
    await openMenu("Spieler");
    expect(await screen.findByRole("menuitem", { name: de.layout.logout, hidden: true })).toBeInTheDocument();
    expect(screen.queryByRole("menuitem", { name: de.layout.manage, hidden: true })).toBeNull();
  });

  it("asks an account without names for them", async () => {
    sessionStorage.clear();
    authUser = makeAuthUser({ first_name: null, last_name: null, profile_complete: false });
    renderWithProviders(<Layout />);
    expect(await screen.findByText(de.profile.title)).toBeInTheDocument();
  });
});

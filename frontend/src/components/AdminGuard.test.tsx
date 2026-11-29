import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import type { AuthUser } from "../hooks/useAuth";
import i18n from "../i18n";
import { makeAuthUser } from "../test/authUser";
import { AdminGuard } from "./AdminGuard";

let authUser: AuthUser | null = null;
vi.mock("../hooks/useAuth", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../hooks/useAuth")>();
  return {
    ...actual,
    useAuth: () => ({ user: authUser, loading: false, connectionError: false, retry: vi.fn() }),
  };
});

function renderGuarded(need?: "staff" | "organizer" | "areas") {
  return render(
    <I18nextProvider i18n={i18n}>
      <MantineProvider>
        <MemoryRouter initialEntries={["/admin"]}>
          <Routes>
            <Route path="/admin" element={<AdminGuard need={need}><p>Verwaltung</p></AdminGuard>} />
            <Route path="/" element={<p>Startseite</p>} />
            <Route path="/login" element={<p>Loginseite</p>} />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </I18nextProvider>
  );
}

describe("AdminGuard", () => {
  it("lets staff into /admin", () => {
    authUser = makeAuthUser({ is_staff: true });
    renderGuarded();
    expect(screen.getByText("Verwaltung")).toBeInTheDocument();
  });

  it("sends a logged-in player to the start page", () => {
    authUser = makeAuthUser();
    renderGuarded();
    expect(screen.getByText("Startseite")).toBeInTheDocument();
    expect(screen.queryByText("Verwaltung")).toBeNull();
  });

  it("sends a visitor without login to /login", () => {
    authUser = null;
    renderGuarded();
    expect(screen.getByText("Loginseite")).toBeInTheDocument();
  });

  it("needs organizer for the cube admin", () => {
    // A helper: in a tournament team, but no area role.
    authUser = makeAuthUser({ is_staff: true, can_create_tournaments: false });
    renderGuarded("organizer");
    expect(screen.getByText("Startseite")).toBeInTheDocument();

    authUser = makeAuthUser({
      is_staff: true, can_create_tournaments: true,
      area_roles: [{ area_id: "a1", area_name: "Bonn", role: "TO" }],
    });
    renderGuarded("organizer");
    expect(screen.getByText("Verwaltung")).toBeInTheDocument();
  });

  it("opens the areas page for a lead", () => {
    authUser = makeAuthUser({
      is_staff: true, can_create_tournaments: true,
      area_roles: [{ area_id: "a1", area_name: "Bonn", role: "LEAD" }],
    });
    renderGuarded("areas");
    expect(screen.getByText("Verwaltung")).toBeInTheDocument();
  });

  it("keeps a TO without lead role out of the areas page", () => {
    authUser = makeAuthUser({
      is_staff: true, can_create_tournaments: true,
      area_roles: [{ area_id: "a1", area_name: "Bonn", role: "TO" }],
    });
    renderGuarded("areas");
    expect(screen.getByText("Startseite")).toBeInTheDocument();
  });

  it("lets a sysadmin in at every stage", () => {
    authUser = makeAuthUser({ is_sysadmin: true, is_staff: true, can_create_tournaments: true });
    renderGuarded("areas");
    expect(screen.getByText("Verwaltung")).toBeInTheDocument();
  });
});

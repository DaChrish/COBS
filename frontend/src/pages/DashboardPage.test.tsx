import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nextProvider } from "react-i18next";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { apiFetch } from "../api/client";
import de from "../i18n/de.json";
import i18n from "../i18n";
import type { AuthUser } from "../hooks/useAuth";
import { makeAuthUser } from "../test/authUser";
import { DashboardPage } from "./DashboardPage";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
const mockFetch = vi.mocked(apiFetch);

let authUser: AuthUser | null = null;
vi.mock("../hooks/useAuth", () => ({
  useAuth: () => ({ user: authUser }),
}));

function renderPage() {
  return render(
    <I18nextProvider i18n={i18n}>
      <MantineProvider>
        <MemoryRouter initialEntries={["/"]}>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/tournament/:id" element={<p>Turnierseite</p>} />
          </Routes>
        </MemoryRouter>
      </MantineProvider>
    </I18nextProvider>
  );
}

beforeEach(() => {
  mockFetch.mockReset();
  mockFetch.mockResolvedValue([] as never);
});

describe("DashboardPage", () => {
  it("sends a guest straight to their tournament", async () => {
    authUser = makeAuthUser({ id: "g1", username: "Anna", is_guest: true, guest_tournament_id: "t1" });
    renderPage();

    expect(await screen.findByText("Turnierseite")).toBeInTheDocument();
    // A guest may not list tournaments; the page does not even ask.
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("lists an account's tournaments", async () => {
    authUser = makeAuthUser({ id: "u1", username: "Chris" });
    renderPage();

    expect(await screen.findByText(de.dashboard.noTournaments)).toBeInTheDocument();
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/mine");
  });
});

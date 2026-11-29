import type { ReactNode } from "react";
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { navigation } from "../api/client";
import { makeAuthUser } from "../test/authUser";
import { AuthProvider, hasLeadRole, meets, useAuth } from "./useAuth";

afterEach(() => {
  sessionStorage.clear();
  vi.restoreAllMocks();
  navigation.leaving = false;
  window.history.pushState({}, "", "/");
});

function wrapper({ children }: { children: ReactNode }) {
  return <AuthProvider>{children}</AuthProvider>;
}

function jsonResponse(body: unknown, status: number) {
  return new Response(JSON.stringify(body), { status });
}

function spyNavigation() {
  return {
    assign: vi.spyOn(navigation, "assign").mockImplementation(() => {}),
    reload: vi.spyOn(navigation, "reload").mockImplementation(() => {}),
  };
}

/** Let pending promise callbacks (e.g. a catch in fetchMe) run. */
async function flush() {
  await act(async () => {
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

describe("useAuth", () => {
  it("keeps the token when /auth/me fails with a network error", async () => {
    localStorage.setItem("token", "abc");
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(localStorage.getItem("token")).toBe("abc");
    expect(result.current.token).toBe("abc");
    expect(result.current.user).toBeNull();
    expect(result.current.connectionError).toBe(true);
  });

  it("keeps the token when /auth/me fails with 500", async () => {
    localStorage.setItem("token", "abc");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("boom", { status: 500 })));
    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(localStorage.getItem("token")).toBe("abc");
    expect(result.current.connectionError).toBe(true);
  });

  it("login clears the dismissed prompt flag", async () => {
    sessionStorage.setItem("profilePromptDismissed", "1");
    const user = makeAuthUser({ first_name: null, last_name: null, profile_complete: false });
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(jsonResponse({ access_token: "tok", token_type: "bearer", user_id: "u1" }, 200))
      .mockResolvedValueOnce(jsonResponse(user, 200)));
    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));
    await act(async () => { await result.current.login("max", "geheim123"); });
    expect(sessionStorage.getItem("profilePromptDismissed")).toBeNull();
    expect(result.current.user).toEqual(user);
  });

  it("refreshUser reloads /auth/me", async () => {
    localStorage.setItem("token", "abc");
    const before = makeAuthUser({ first_name: null, last_name: null, profile_complete: false });
    const after = makeAuthUser();
    vi.stubGlobal("fetch", vi.fn()
      .mockResolvedValueOnce(jsonResponse(before, 200))
      .mockResolvedValueOnce(jsonResponse(after, 200)));
    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.user).toEqual(before));
    await act(async () => { await result.current.refreshUser(); });
    expect(result.current.user).toEqual(after);
  });

  it("retry loads the user once the server answers again", async () => {
    localStorage.setItem("token", "abc");
    const user = makeAuthUser();
    vi.stubGlobal("fetch", vi.fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(jsonResponse(user, 200)));
    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.connectionError).toBe(true));
    act(() => result.current.retry());
    await waitFor(() => expect(result.current.user).toEqual(user));
    expect(result.current.connectionError).toBe(false);
    expect(result.current.loading).toBe(false);
  });

  it("drops the session when the server rejects the token", async () => {
    const nav = spyNavigation();
    localStorage.setItem("token", "expired");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "Invalid token" }, 401)));
    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(nav.assign).toHaveBeenCalledWith("/login"));
    await flush();
    expect(localStorage.getItem("token")).toBeNull();
    expect(result.current.user).toBeNull();
    expect(nav.reload).not.toHaveBeenCalled();
  });

  it("an expired token on /join leaves a logged-out visitor on the join page", async () => {
    const nav = spyNavigation();
    window.history.pushState({}, "", "/join");
    localStorage.setItem("token", "expired");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "Invalid token" }, 401)));
    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.connectionError).toBe(false);
    expect(result.current.user).toBeNull();
    expect(result.current.token).toBeNull();
    expect(localStorage.getItem("token")).toBeNull();
    expect(nav.assign).not.toHaveBeenCalled();
    expect(nav.reload).not.toHaveBeenCalled();
  });

  it("restores the admin session when an impersonation token is rejected", async () => {
    const nav = spyNavigation();
    localStorage.setItem("token", "player-token");
    localStorage.setItem("admin_token", "admin-token");
    const removeItem = vi.spyOn(Storage.prototype, "removeItem");
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse({ detail: "Invalid token" }, 401)));
    renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(nav.reload).toHaveBeenCalled());
    await flush();
    expect(localStorage.getItem("token")).toBe("admin-token");
    expect(localStorage.getItem("admin_token")).toBeNull();
    expect(removeItem.mock.calls).toEqual([["admin_token"]]);
    expect(nav.assign).not.toHaveBeenCalled();
  });

  it("keeps a newer login when a stale /auth/me is rejected", async () => {
    const nav = spyNavigation();
    localStorage.setItem("token", "old-token");
    let answer!: (res: Response) => void;
    vi.stubGlobal("fetch", vi.fn().mockReturnValue(
      new Promise<Response>((resolve) => { answer = resolve; })));
    const { result } = renderHook(() => useAuth(), { wrapper });
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    // Logged in again elsewhere (e.g. another tab) before the answer arrives.
    localStorage.setItem("token", "new-token");
    await act(async () => {
      answer(jsonResponse({ detail: "Invalid token" }, 401));
    });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(localStorage.getItem("token")).toBe("new-token");
    expect(nav.assign).not.toHaveBeenCalled();
    expect(nav.reload).not.toHaveBeenCalled();
  });
});

describe("meets", () => {
  const lead = makeAuthUser({
    is_staff: true, can_create_tournaments: true,
    area_roles: [{ area_id: "a1", area_name: "Bonn", role: "LEAD" }],
  });
  const to = makeAuthUser({
    is_staff: true, can_create_tournaments: true,
    area_roles: [{ area_id: "a1", area_name: "Bonn", role: "TO" }],
  });
  const helper = makeAuthUser({ is_staff: true });
  const player = makeAuthUser();
  const sysadmin = makeAuthUser({ is_sysadmin: true, is_staff: true, can_create_tournaments: true });

  it.each([
    ["sysadmin", sysadmin, [true, true, true]],
    ["lead", lead, [true, true, true]],
    ["TO", to, [true, true, false]],
    ["helper", helper, [true, false, false]],
    ["player", player, [false, false, false]],
  ] as const)("gives a %s the right stages", (_, user, [staff, organizer, areas]) => {
    expect([meets(user, "staff"), meets(user, "organizer"), meets(user, "areas")])
      .toEqual([staff, organizer, areas]);
  });

  it("hasLeadRole sees a lead role in any area", () => {
    expect(hasLeadRole(lead)).toBe(true);
    expect(hasLeadRole(to)).toBe(false);
    expect(hasLeadRole(makeAuthUser({
      area_roles: [
        { area_id: "a1", area_name: "Bonn", role: "TO" },
        { area_id: "a2", area_name: "Köln", role: "LEAD" },
      ],
    }))).toBe(true);
  });
});

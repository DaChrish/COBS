import type { ReactNode } from "react";
import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { navigation } from "../api/client";
import { AuthProvider, useAuth } from "./useAuth";

afterEach(() => {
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

  it("retry loads the user once the server answers again", async () => {
    localStorage.setItem("token", "abc");
    const user = { id: "u1", username: "max", is_admin: false };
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

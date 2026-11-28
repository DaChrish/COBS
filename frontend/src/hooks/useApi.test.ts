import { act, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../api/client";
import { renderHookWithProviders } from "../test/render";
import { useApi } from "./useApi";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);

/** A promise the test resolves or rejects by hand. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

/** Each apiFetch call gets the next deferred, in call order. */
function queueResponses(count: number) {
  const calls = Array.from({ length: count }, () => deferred<unknown>());
  let n = 0;
  mockFetch.mockImplementation(() => calls[n++].promise as Promise<never>);
  return calls;
}

function setup(initialPath: string | null) {
  return renderHookWithProviders(
    ({ path }: { path: string | null }) => useApi<string>(path),
    { initialProps: { path: initialPath } },
  );
}

beforeEach(() => {
  mockFetch.mockReset();
});

describe("useApi", () => {
  it("is loading until the first response", async () => {
    const calls = queueResponses(1);
    const { result } = setup("/a");

    expect(result.current.loading).toBe(true);
    expect(result.current.data).toBeNull();

    await act(async () => calls[0].resolve("A1"));

    expect(result.current.loading).toBe(false);
    expect(result.current.data).toBe("A1");
  });

  it("keeps loading false and data in place during refetch", async () => {
    const calls = queueResponses(2);
    const { result } = setup("/a");
    await act(async () => calls[0].resolve("A1"));

    act(() => { void result.current.refetch(); });

    // The refetch is still pending: no loader, the old data stays.
    expect(mockFetch).toHaveBeenCalledTimes(2);
    expect(result.current.loading).toBe(false);
    expect(result.current.data).toBe("A1");
  });

  it("replaces data when refetch resolves", async () => {
    const calls = queueResponses(2);
    const { result } = setup("/a");
    await act(async () => calls[0].resolve("A1"));

    act(() => { void result.current.refetch(); });
    await act(async () => calls[1].resolve("A2"));

    expect(result.current.data).toBe("A2");
    expect(result.current.loading).toBe(false);
  });

  it("resets to loading when the path changes", async () => {
    const calls = queueResponses(2);
    const { result, rerender } = setup("/a");
    await act(async () => calls[0].resolve("A1"));

    rerender({ path: "/b" });

    // Data of /a must never show up as data of /b.
    expect(result.current.data).toBeNull();
    expect(result.current.loading).toBe(true);
    expect(mockFetch).toHaveBeenLastCalledWith("/b");

    await act(async () => calls[1].resolve("B1"));
    expect(result.current.data).toBe("B1");
    expect(result.current.loading).toBe(false);
  });

  it("keeps old data and sets error when a refetch fails", async () => {
    const calls = queueResponses(2);
    const { result } = setup("/a");
    await act(async () => calls[0].resolve("A1"));

    act(() => { void result.current.refetch(); });
    await act(async () => calls[1].reject(new Error("boom")));

    expect(result.current.data).toBe("A1");
    expect(result.current.error).toBe("boom");
    expect(result.current.loading).toBe(false);
  });

  it("ignores a late response for a previous path", async () => {
    const calls = queueResponses(2);
    const { result, rerender } = setup("/a");

    rerender({ path: "/b" });
    await act(async () => calls[1].resolve("B1"));
    // The answer for /a arrives after the one for /b.
    await act(async () => calls[0].resolve("A1"));

    expect(result.current.data).toBe("B1");
    expect(result.current.loading).toBe(false);
  });

  it("the latest refetch wins", async () => {
    const calls = queueResponses(3);
    const { result } = setup("/a");
    await act(async () => calls[0].resolve("A1"));

    act(() => { void result.current.refetch(); });
    act(() => { void result.current.refetch(); });
    // The second refetch answers first, the first one answers late.
    await act(async () => calls[2].resolve("A3"));
    await act(async () => calls[1].resolve("A2"));

    expect(result.current.data).toBe("A3");
  });

  it("refetch resolves once the data is in place, to the error or null", async () => {
    const calls = queueResponses(3);
    const { result } = setup("/a");
    await act(async () => calls[0].resolve("A1"));

    let ok!: Promise<string | null>;
    act(() => { ok = result.current.refetch(); });
    await act(async () => calls[1].resolve("A2"));
    await expect(ok).resolves.toBeNull();
    expect(result.current.data).toBe("A2");

    let failed!: Promise<string | null>;
    act(() => { failed = result.current.refetch(); });
    await act(async () => calls[2].reject(new Error("boom")));
    await expect(failed).resolves.toBe("boom");
  });

  it("is not loading without a path", async () => {
    const { result } = setup(null);

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.data).toBeNull();
    expect(mockFetch).not.toHaveBeenCalled();
  });
});

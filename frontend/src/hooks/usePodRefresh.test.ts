import { act, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../api/client";
import type { Draft } from "../api/types";
import { renderHookWithProviders } from "../test/render";
import { usePodRefresh } from "./usePodRefresh";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});

const mockFetch = vi.mocked(apiFetch);
const DRAFTS_PATH = "/tournaments/t1/drafts";

function draft(id: string, round: number): Draft {
  return { id, round_number: round, status: "ACTIVE", pods: [] };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

function draftCalls() {
  return mockFetch.mock.calls.filter(([path]) => path === DRAFTS_PATH).length;
}

beforeEach(() => {
  mockFetch.mockReset();
  mockFetch.mockResolvedValue([draft("d1", 1)] as never);
});

describe("usePodRefresh", () => {
  it("loads nothing while disabled, also on reload", async () => {
    const { result } = renderHookWithProviders(() => usePodRefresh("t1", false));
    await act(async () => {});
    const key = result.current.refreshKey;

    await act(async () => result.current.reload());

    expect(mockFetch).not.toHaveBeenCalled();
    expect(result.current.drafts).toBeNull();
    expect(result.current.refreshKey).toBe(key);
  });

  it("loads the drafts once enabled", async () => {
    const { result, rerender } = renderHookWithProviders(
      ({ enabled }: { enabled: boolean }) => usePodRefresh("t1", enabled),
      { initialProps: { enabled: false } },
    );
    await act(async () => {});
    expect(draftCalls()).toBe(0);

    rerender({ enabled: true });

    await waitFor(() => expect(result.current.drafts).toEqual([draft("d1", 1)]));
    expect(draftCalls()).toBe(1);
  });

  it("changes the key only after the fresh drafts are in place", async () => {
    const { result } = renderHookWithProviders(() => usePodRefresh("t1", true));
    await waitFor(() => expect(result.current.drafts).not.toBeNull());
    const key = result.current.refreshKey;
    const fresh = deferred<Draft[]>();
    mockFetch.mockReturnValueOnce(fresh.promise as never);

    let done!: Promise<void>;
    act(() => {
      done = result.current.reload();
    });
    await act(async () => {});
    expect(result.current.refreshKey).toBe(key);

    await act(async () => {
      fresh.resolve([draft("d2", 2)]);
      await done;
    });

    expect(result.current.drafts).toEqual([draft("d2", 2)]);
    expect(result.current.refreshKey).not.toBe(key);
  });

  it("changes the key once for overlapping reloads, after the later one", async () => {
    const { result } = renderHookWithProviders(() => usePodRefresh("t1", true));
    await waitFor(() => expect(result.current.drafts).not.toBeNull());
    const key = result.current.refreshKey;
    const first = deferred<Draft[]>();
    const second = deferred<Draft[]>();
    mockFetch.mockReturnValueOnce(first.promise as never).mockReturnValueOnce(second.promise as never);

    let firstDone!: Promise<void>;
    let secondDone!: Promise<void>;
    act(() => {
      firstDone = result.current.reload();
      secondDone = result.current.reload();
    });
    await act(async () => {
      first.resolve([draft("d1", 1), draft("d2", 2)]);
      await firstDone;
    });
    expect(result.current.refreshKey).toBe(key);

    await act(async () => {
      second.resolve([draft("d1", 1)]);
      await secondDone;
    });
    const after = result.current.refreshKey;
    expect(after).not.toBe(key);
    expect(result.current.drafts).toEqual([draft("d1", 1)]);
  });

  it("reports a failed load", async () => {
    mockFetch.mockRejectedValue(new Error("boom"));
    const { result } = renderHookWithProviders(() => usePodRefresh("t1", true));

    await waitFor(() => expect(result.current.error).not.toBeNull());
  });
});

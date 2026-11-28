import { act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch, apiUpload } from "../api/client";
import { notifyError } from "../utils/notify";
import de from "../i18n/de.json";
import { renderHookWithProviders } from "../test/render";
import { usePhotoUpload } from "./usePhotoUpload";

vi.mock("../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../api/client")>();
  return { ...actual, apiFetch: vi.fn(), apiUpload: vi.fn() };
});
vi.mock("../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));

const mockUpload = vi.mocked(apiUpload);
const mockFetch = vi.mocked(apiFetch);
const mockNotifyError = vi.mocked(notifyError);

function file(name: string) {
  return new File(["x"], name, { type: "image/jpeg" });
}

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

function setup(draftId: string | undefined) {
  const onChanged = vi.fn().mockResolvedValue(undefined);
  const hook = renderHookWithProviders(() =>
    usePhotoUpload({ tournamentId: "t1", draftId, onChanged }));
  return { ...hook, onChanged };
}

beforeEach(() => {
  mockUpload.mockReset();
  mockFetch.mockReset();
  mockNotifyError.mockReset();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("usePhotoUpload", () => {
  it("counts progress per file", async () => {
    const calls = [deferred<unknown>(), deferred<unknown>(), deferred<unknown>()];
    let n = 0;
    mockUpload.mockImplementation(() => calls[n++].promise);
    const { result } = setup("d1");

    let running!: Promise<void>;
    act(() => {
      running = result.current.uploadFiles([file("a.jpg"), file("b.jpg"), file("c.jpg")], "DECK");
    });
    expect(result.current.upload).toEqual({ type: "DECK", done: 0, total: 3 });

    await act(async () => calls[0].resolve({}));
    expect(result.current.upload).toEqual({ type: "DECK", done: 1, total: 3 });

    await act(async () => calls[1].resolve({}));
    expect(result.current.upload).toEqual({ type: "DECK", done: 2, total: 3 });

    await act(async () => {
      calls[2].resolve({});
      await running;
    });
    expect(result.current.upload).toBeNull();
    expect(mockUpload).toHaveBeenCalledTimes(3);
    expect(mockUpload.mock.calls[0][0]).toBe("/tournaments/t1/drafts/d1/photos/DECK");
    expect((mockUpload.mock.calls[0][1] as FormData).get("file")).toBeInstanceOf(File);
    expect(mockNotifyError).not.toHaveBeenCalled();
  });

  it("stops at the first failure and reports the server text", async () => {
    mockUpload
      .mockResolvedValueOnce({})
      .mockRejectedValueOnce(new ApiError(400, "Invalid image file"))
      .mockResolvedValueOnce({});
    const { result } = setup("d1");

    await act(() => result.current.uploadFiles([file("a.jpg"), file("b.txt"), file("c.jpg")], "POOL"));

    expect(mockUpload).toHaveBeenCalledTimes(2);
    expect(mockNotifyError).toHaveBeenCalledTimes(1);
    const message = mockNotifyError.mock.calls[0][0];
    expect(message).toContain(de.errors.server.invalidImage);
    expect(message).toContain("b.txt");
    expect(message).toContain("c.jpg"); // named as not uploaded
  });

  it("shows a rejected file's server text translated, with the file name", async () => {
    mockUpload.mockRejectedValueOnce(new ApiError(400, "Invalid image file"));
    const { result } = setup("d1");

    await act(() => result.current.uploadFiles([file("notes.txt")], "POOL"));

    expect(mockNotifyError).toHaveBeenCalledWith(`notes.txt: ${de.errors.server.invalidImage}`);
  });

  it("refreshes photos even after a failure", async () => {
    mockUpload.mockRejectedValueOnce(new ApiError(400, "Invalid image file"));
    const { result, onChanged } = setup("d1");

    await act(() => result.current.uploadFiles([file("a.txt")], "POOL"));

    expect(onChanged).toHaveBeenCalledTimes(1);
  });

  it("clears the upload state after a failure", async () => {
    mockUpload.mockRejectedValueOnce(new ApiError(400, "Invalid image file"));
    const { result } = setup("d1");

    await act(() => result.current.uploadFiles([file("a.txt")], "POOL"));

    expect(result.current.upload).toBeNull();
  });

  it("reports a failed delete", async () => {
    mockFetch.mockRejectedValueOnce(new ApiError(404, "Photo not found"));
    const { result } = setup("d1");

    await act(() => result.current.deletePhoto("p1"));

    expect(mockFetch).toHaveBeenCalledWith(
      "/tournaments/t1/drafts/d1/photos/item/p1", { method: "DELETE" });
    expect(mockNotifyError).toHaveBeenCalledWith(de.errors.server.photoNotFound);
  });

  it("keeps the files sent before a failure and refreshes so they show", async () => {
    mockUpload
      .mockResolvedValueOnce({})
      .mockRejectedValueOnce(new ApiError(400, "Invalid image file"));
    const { result, onChanged } = setup("d1");

    await act(() => result.current.uploadFiles([file("a.jpg"), file("b.txt")], "DECK"));

    expect(mockUpload).toHaveBeenCalledTimes(2);
    expect((mockUpload.mock.calls[0][1] as FormData).get("file")).toHaveProperty("name", "a.jpg");
    expect(onChanged).toHaveBeenCalledTimes(1);
    expect(onChanged.mock.invocationCallOrder[0])
      .toBeGreaterThan(mockUpload.mock.invocationCallOrder[1]);
  });

  it("explains a rejection without a server text, e.g. 413 from the proxy", async () => {
    mockUpload.mockRejectedValueOnce(new ApiError(413, null));
    const { result } = setup("d1");

    await act(() => result.current.uploadFiles([file("big.jpg")], "DECK"));

    const message = mockNotifyError.mock.calls[0][0];
    expect(message).toBe(`big.jpg: ${de.errors.tooLarge}`);
  });

  it("names the file and explains a server outage when the server sends no text", async () => {
    mockUpload.mockRejectedValueOnce(new ApiError(502, null));
    const { result } = setup("d1");

    await act(() => result.current.uploadFiles([file("a.jpg")], "DECK"));

    const message = mockNotifyError.mock.calls[0][0];
    expect(message).toBe(`a.jpg: ${de.errors.serverUnavailable}`);
  });

  it("explains a network failure", async () => {
    mockUpload.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const { result } = setup("d1");

    await act(() => result.current.uploadFiles([file("a.jpg")], "DECK"));

    expect(mockNotifyError.mock.calls[0][0]).toBe(`a.jpg: ${de.errors.noConnection}`);
    expect(result.current.upload).toBeNull();
  });

  it("reports a failed refresh instead of swallowing it", async () => {
    mockUpload.mockResolvedValueOnce({});
    const { result, onChanged } = setup("d1");
    onChanged.mockRejectedValueOnce(new TypeError("Failed to fetch"));

    await act(() => result.current.uploadFiles([file("a.jpg")], "DECK"));

    expect(mockNotifyError).toHaveBeenCalledWith(expect.stringContaining(de.draft.photosLoadFailed));
    expect(result.current.upload).toBeNull();
  });

  it("ignores a second upload and a delete while one is running", async () => {
    const first = deferred<unknown>();
    mockUpload.mockReturnValueOnce(first.promise);
    const { result } = setup("d1");

    let running!: Promise<void>;
    act(() => {
      running = result.current.uploadFiles([file("a.jpg")], "POOL");
    });
    await act(() => result.current.uploadFiles([file("b.jpg")], "DECK"));
    await act(() => result.current.deletePhoto("p1"));
    expect(mockUpload).toHaveBeenCalledTimes(1);
    expect(mockFetch).not.toHaveBeenCalled();
    expect(result.current.upload).toEqual({ type: "POOL", done: 0, total: 1 });

    await act(async () => {
      first.resolve({});
      await running;
    });
    expect(result.current.upload).toBeNull();
  });

  it("does nothing without a draft or without files", async () => {
    const { result, onChanged } = setup(undefined);

    await act(() => result.current.uploadFiles([file("a.jpg")], "POOL"));
    await act(() => result.current.deletePhoto("p1"));

    expect(mockUpload).not.toHaveBeenCalled();
    expect(mockFetch).not.toHaveBeenCalled();
    expect(onChanged).not.toHaveBeenCalled();
  });
});

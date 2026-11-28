import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { ApiError, apiFetch, apiFetchBlob } from "../../api/client";
import type { BatchAnalysis } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { notifyError } from "../../utils/notify";
import { OptimizerPlayground } from "./OptimizerPlayground";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn(), apiFetchBlob: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));

const mockFetch = vi.mocked(apiFetch);
const mockFetchBlob = vi.mocked(apiFetchBlob);
const mockNotifyError = vi.mocked(notifyError);

const texts = de.optimizerPlayground;

const batch = {
  id: "b1", label: "Lauf 1", num_players: 16, num_cubes: 4, max_rounds: 3,
  swiss_rounds_per_draft: 3, num_simulations: 10,
  avg_desired_pct: 50, avg_neutral_pct: 30, avg_avoid_pct: 20,
  min_desired_pct: 40, max_desired_pct: 60, min_avoid_pct: 10, max_avoid_pct: 30,
  total_time_ms: 1234,
} as unknown as BatchAnalysis;

/** Answers per path; a path mapped to an Error rejects with it. */
function serve(responses: Record<string, unknown>) {
  mockFetch.mockImplementation(async (path: string) => {
    const response = path in responses ? responses[path] : [];
    if (response instanceof Error) throw response;
    return response as never;
  });
}

const defaults = {
  "/tournaments": [{ id: "t1", name: "Turnier A" }],
  "/batch-analysis": [],
};

beforeEach(() => {
  mockFetch.mockReset();
  mockFetchBlob.mockReset();
  mockNotifyError.mockReset();
  serve(defaults);
});

async function selectTournament(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("textbox", { name: texts.tournament }));
  await user.click(await screen.findByRole("option", { name: "Turnier A", hidden: true }));
}

async function openBatchTab(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole("tab", { name: texts.batchAnalysis }));
}

function csvButton() {
  const row = screen.getByText("Lauf 1").closest("tr")!;
  return within(row).getAllByRole("button")[0];
}

describe("OptimizerPlayground", () => {
  it("shows an error when the tournament list cannot be loaded", async () => {
    serve({ ...defaults, "/tournaments": new TypeError("Failed to fetch") });
    renderWithProviders(<OptimizerPlayground />);

    expect(await screen.findByText(
      `${texts.tournamentsLoadFailed}: ${de.errors.noConnection}`,
    )).toBeInTheDocument();
  });

  it("shows an error when the vote summary cannot be loaded", async () => {
    serve({ ...defaults, "/tournaments/t1/votes/summary": new TypeError("Failed to fetch") });
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);

    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith(
      `${texts.voteSummaryLoadFailed}: ${de.errors.noConnection}`,
    ));
  });

  it("shows an error when the saved batch analyses cannot be loaded", async () => {
    serve({ ...defaults, "/batch-analysis": new ApiError(500, null) });
    renderWithProviders(<OptimizerPlayground />);

    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith(
      `${texts.batchAnalysesLoadFailed}: ${de.errors.requestFailed.replace("{{status}}", "500")}`,
    ));
  });

  it("shows an error when the CSV download fails", async () => {
    serve({ ...defaults, "/batch-analysis": [batch] });
    mockFetchBlob.mockRejectedValue(new ApiError(404, "Batch analysis not found"));
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await openBatchTab(user);
    await user.click(csvButton());

    // The server's own text, as it sent it
    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith("Batch analysis not found"));
    expect(mockFetchBlob).toHaveBeenCalledWith("/batch-analysis/b1/csv");
  });

  it("stays usable after a failed request", async () => {
    serve({ ...defaults, "/batch-analysis": [batch] });
    mockFetchBlob
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(new Blob(["a,b"]));
    // jsdom has no blob URLs
    const createObjectURL = vi.fn(() => "blob:csv");
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: vi.fn(), configurable: true });
    // jsdom cannot navigate to the blob URL
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    onTestFinished(() => {
      click.mockRestore();
      delete (URL as { createObjectURL?: unknown }).createObjectURL;
      delete (URL as { revokeObjectURL?: unknown }).revokeObjectURL;
    });
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await openBatchTab(user);

    await user.click(csvButton());
    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith(
      `${texts.csvDownloadFailed}: ${de.errors.noConnection}`,
    ));

    // The same button works again, and the list is still there
    await user.click(csvButton());
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    expect(createObjectURL).toHaveBeenCalledTimes(1);
    expect(mockNotifyError).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Lauf 1")).toBeInTheDocument();
  });
});

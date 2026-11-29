import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, onTestFinished, vi } from "vitest";
import { ApiError, apiFetch, apiFetchBlob } from "../../api/client";
import type { BatchAnalysis, OptimizerValues } from "../../api/types";
import type { AuthUser } from "../../hooks/useAuth";
import de from "../../i18n/de.json";
import { makeAuthUser } from "../../test/authUser";
import { renderWithProviders } from "../../test/render";
import { notifyError } from "../../utils/notify";
import { OptimizerPlayground } from "./OptimizerPlayground";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn(), apiFetchBlob: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));
/** A sysadmin by default, who also gets the batch analysis. */
let authUser: AuthUser;
vi.mock("../../hooks/useAuth", () => ({ useAuth: () => ({ user: authUser }) }));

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

/** Answers per path ("POST /path" for a POST only); a path mapped to an Error rejects with it. */
function serve(responses: Record<string, unknown>) {
  mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
    const key = init?.method ? `${init.method} ${path}` : path;
    const response = key in responses ? responses[key] : path in responses ? responses[path] : [];
    if (response instanceof Error) throw response;
    return response as never;
  });
}

const serverDefaults: OptimizerValues = {
  score_want: 5, score_avoid: -200, score_neutral: 0, early_round_bonus: 3,
  lower_standing_bonus: 0.3, repeat_avoid_multiplier: 2.5, avoid_penalty_scaling: 1, avoid_penalty_formula: "arccot_norm",
};

function tournamentConfig(values: Partial<OptimizerValues>) {
  return { values: { ...serverDefaults, ...values }, is_default: false, defaults: serverDefaults };
}

const simulation = {
  id: "s1", tournament_id: "t1", label: "", config: {}, result: { pods: [] },
  total_desired: 0, total_neutral: 0, total_avoid: 0, objective_score: 0,
  max_standings_diff: 0, player_count: 0, pod_count: 0, solver_time_ms: 0, created_at: null,
};

const defaults = {
  "/tournaments": [{ id: "t1", name: "Turnier A" }, { id: "t2", name: "Turnier B" }],
  "/batch-analysis": [],
  "/optimizer-config/defaults": serverDefaults,
  "/tournaments/t1/optimizer-config": tournamentConfig({}),
  "/tournaments/t2/optimizer-config": tournamentConfig({}),
  "POST /tournaments/t1/simulate-draft": simulation,
};

beforeEach(() => {
  authUser = makeAuthUser({ is_sysadmin: true, is_staff: true, can_create_tournaments: true });
  mockFetch.mockReset();
  mockFetchBlob.mockReset();
  mockNotifyError.mockReset();
  serve(defaults);
});

async function selectTournament(user: ReturnType<typeof userEvent.setup>, name = "Turnier A") {
  await user.click(screen.getByRole("textbox", { name: texts.tournament }));
  await user.click(await screen.findByRole("option", { name, hidden: true }));
}

function field(name: string) {
  return screen.getByRole("textbox", { name });
}

function postBody(path: string) {
  const call = mockFetch.mock.calls.find(([p, init]) => p === path && init?.method === "POST");
  return call ? JSON.parse(call[1]!.body as string) : undefined;
}

async function openBatchConfig(user: ReturnType<typeof userEvent.setup>) {
  await openBatchTab(user);
  await user.click(screen.getByRole("button", { name: texts.optimizerConfig }));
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

  it("starts from the server defaults", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);
    await waitFor(() => expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/optimizer-config"));

    expect(await screen.findByRole("textbox", { name: "repeat_avoid_multiplier" })).toHaveValue("2.5");

    await openBatchConfig(user);
    expect(await screen.findByRole("textbox", { name: "repeat_avoid_multiplier" })).toHaveValue("2.5");
  });

  it("loads the tournament's values on selection", async () => {
    serve({ ...defaults, "/tournaments/t1/optimizer-config": tournamentConfig({ score_want: 9 }) });
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);

    await waitFor(() => expect(field("score_want")).toHaveValue("9"));
    await user.click(screen.getByRole("button", { name: texts.simulate }));

    await waitFor(() => expect(postBody("/tournaments/t1/simulate-draft")).toBeDefined());
    expect(postBody("/tournaments/t1/simulate-draft")).toMatchObject({ ...serverDefaults, score_want: 9 });
  });

  it("ignores a late answer for a previous tournament", async () => {
    let answerT1!: (value: unknown) => void;
    const t1Answer = new Promise((resolve) => { answerT1 = resolve; });
    serve({
      ...defaults,
      "/tournaments/t1/optimizer-config": t1Answer,
      "/tournaments/t2/optimizer-config": tournamentConfig({ score_want: 4 }),
    });
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user, "Turnier A");
    await selectTournament(user, "Turnier B");
    await waitFor(() => expect(field("score_want")).toHaveValue("4"));

    answerT1(tournamentConfig({ score_want: 9 }));
    await t1Answer;
    // Give the late answer a chance to land
    await new Promise((resolve) => setTimeout(resolve, 0));

    expect(field("score_want")).toHaveValue("4");
  });

  it("reports a failing tournament config and keeps the fields", async () => {
    serve({ ...defaults, "/tournaments/t1/optimizer-config": new TypeError("Failed to fetch") });
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);

    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith(
      `${de.optimizerConfig.loadFailed}: ${de.errors.noConnection}`,
    ));
    expect(field("repeat_avoid_multiplier")).toHaveValue("2.5");
  });

  it("blocks simulating while a field is empty", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);
    await waitFor(() => expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/optimizer-config"));

    await user.clear(await screen.findByRole("textbox", { name: "score_want" }));

    const simulate = screen.getByRole("button", { name: texts.simulate });
    expect(simulate).toBeDisabled();
    expect(screen.getByRole("button", { name: texts.multiRun })).toBeDisabled();
    await user.click(simulate);
    expect(postBody("/tournaments/t1/simulate-draft")).toBeUndefined();
  });

  it("blocks simulating while the tournament's values are loading", async () => {
    let answer!: (value: unknown) => void;
    const pending = new Promise((resolve) => { answer = resolve; });
    serve({ ...defaults, "/tournaments/t1/optimizer-config": pending });
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);
    await screen.findByRole("textbox", { name: "score_want" });

    const simulate = screen.getByRole("button", { name: texts.simulate });
    expect(simulate).toBeDisabled();
    expect(screen.getByRole("button", { name: texts.multiRun })).toBeDisabled();
    expect(screen.getByRole("button", { name: de.optimizerConfig.applyButton })).toBeDisabled();
    // The reroll button only shows with a custom seed for the rounds
    await user.click(screen.getAllByRole("switch", { name: new RegExp(`^${texts.useTournamentSeed}`) })[1]);
    expect(screen.getByRole("button", { name: texts.multiReroll })).toBeDisabled();

    answer(tournamentConfig({ score_want: 9 }));
    await waitFor(() => expect(simulate).toBeEnabled());
    expect(field("score_want")).toHaveValue("9");
    expect(screen.getByRole("button", { name: texts.multiRun })).toBeEnabled();
    expect(screen.getByRole("button", { name: de.optimizerConfig.applyButton })).toBeEnabled();
  });

  it("keeps simulating locked after the tournament's values failed to load", async () => {
    serve({ ...defaults, "/tournaments/t1/optimizer-config": new TypeError("Failed to fetch") });
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);
    await waitFor(() => expect(mockNotifyError).toHaveBeenCalled());

    const simulate = screen.getByRole("button", { name: texts.simulate });
    expect(simulate).toBeDisabled();
    expect(screen.getByRole("button", { name: texts.multiRun })).toBeDisabled();
    expect(screen.getByRole("button", { name: de.optimizerConfig.applyButton })).toBeDisabled();

    // Another tournament that loads frees them
    await selectTournament(user, "Turnier B");
    await waitFor(() => expect(simulate).toBeEnabled());

    // Back to the failing one: locked again, until reset to the defaults
    await selectTournament(user, "Turnier A");
    await waitFor(() => expect(mockFetch.mock.calls.filter(([p]) => p === "/tournaments/t1/optimizer-config")).toHaveLength(2));
    await waitFor(() => expect(simulate).toBeDisabled());
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(simulate).toBeDisabled();
    await user.click(screen.getAllByRole("button", { name: texts.reset })[0]);
    expect(simulate).toBeEnabled();
    expect(screen.getByRole("button", { name: texts.multiRun })).toBeEnabled();
  });

  it("opens the apply dialog with the selected tournament and the current fields", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);
    await waitFor(() => expect(screen.getByRole("button", { name: texts.simulate })).toBeEnabled());

    await user.clear(field("score_want"));
    await user.type(field("score_want"), "8");
    await user.click(screen.getByRole("button", { name: de.optimizerConfig.applyButton }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("textbox", { name: de.optimizerConfig.applyTarget })).toHaveValue("Turnier A");
    await waitFor(() => expect(within(dialog).getByText("score_want").nextElementSibling).toHaveTextContent("5 → 8"));
  });

  it("offers applying from the batch tab", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await openBatchConfig(user);
    await screen.findByRole("textbox", { name: "score_want" });

    await user.click(screen.getByRole("button", { name: de.optimizerConfig.applyButton }));

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("textbox", { name: de.optimizerConfig.applyTarget })).toHaveValue("");
    expect(within(dialog).getByRole("button", { name: de.optimizerConfig.applyConfirm })).toBeDisabled();
  });

  it("blocks applying while a field is empty", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await selectTournament(user);
    await waitFor(() => expect(screen.getByRole("button", { name: texts.simulate })).toBeEnabled());

    await user.clear(field("score_want"));
    expect(screen.getByRole("button", { name: de.optimizerConfig.applyButton })).toBeDisabled();

    await openBatchConfig(user);
    await user.clear(await screen.findByRole("textbox", { name: "score_want" }));
    expect(screen.getByRole("button", { name: de.optimizerConfig.applyButton })).toBeDisabled();
  });

  it("blocks the batch analysis while a field is empty", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await openBatchConfig(user);

    await user.clear(await screen.findByRole("textbox", { name: "score_want" }));

    expect(screen.getByRole("button", { name: texts.startAnalysis })).toBeDisabled();
  });

  it("sends the batch values from the form", async () => {
    serve({
      ...defaults,
      "POST /batch-analysis": {
        ...batch, vote_distribution: { desired: 0.4, neutral: 0.3, avoid: 0.3 },
        player_profiles: [], optimizer_config: {}, simulations: [],
      },
    });
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await openBatchConfig(user);
    await screen.findByRole("textbox", { name: "score_want" });

    await user.click(screen.getByRole("button", { name: texts.startAnalysis }));

    await waitFor(() => expect(postBody("/batch-analysis")).toBeDefined());
    expect(postBody("/batch-analysis").optimizer_config).toEqual(serverDefaults);
  });

  it("reset restores the server defaults including the formula", async () => {
    const user = userEvent.setup();
    renderWithProviders(<OptimizerPlayground />);
    await openBatchConfig(user);

    const formula = await screen.findByRole("textbox", { name: "avoid_penalty_formula" });
    await user.click(formula);
    await user.click(await screen.findByRole("option", { name: de.optimizerConfig.formula.cosine, hidden: true }));
    expect(formula).toHaveValue(de.optimizerConfig.formula.cosine);

    await user.click(screen.getByRole("button", { name: texts.reset }));

    expect(formula).toHaveValue(`${de.optimizerConfig.formula.arccot_norm} ${de.optimizerConfig.defaultSuffix}`);
  });

  it("reports failing defaults", async () => {
    serve({ ...defaults, "/optimizer-config/defaults": new ApiError(500, null) });
    renderWithProviders(<OptimizerPlayground />);

    const alerts = await screen.findAllByText(
      `${de.optimizerConfig.defaultsLoadFailed}: ${de.errors.requestFailed.replace("{{status}}", "500")}`,
    );
    expect(alerts.length).toBeGreaterThan(0);
  });

  it("hides the batch tab for non-sysadmins", async () => {
    authUser = makeAuthUser({ is_staff: true });
    renderWithProviders(<OptimizerPlayground />);

    expect(await screen.findByRole("tab", { name: texts.singleSimulation })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: texts.batchAnalysis })).not.toBeInTheDocument();
    // The batch analyses are not loaded either, so no 403 is reported.
    await waitFor(() => expect(mockFetch).toHaveBeenCalledWith("/tournaments"));
    expect(mockFetch.mock.calls.some(([path]) => path === "/batch-analysis")).toBe(false);
    expect(mockNotifyError).not.toHaveBeenCalled();
  });
});

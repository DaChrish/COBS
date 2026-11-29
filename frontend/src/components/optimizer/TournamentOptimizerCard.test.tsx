import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { OptimizerValues, TournamentOptimizerConfig } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { notifyError, notifySuccess } from "../../utils/notify";
import { TournamentOptimizerCard } from "./TournamentOptimizerCard";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));

const mockFetch = vi.mocked(apiFetch);
const mockNotifyError = vi.mocked(notifyError);
const mockNotifySuccess = vi.mocked(notifySuccess);

const texts = de.optimizerConfig;
const PATH = "/tournaments/t1/optimizer-config";

const defaults: OptimizerValues = {
  score_want: 5, score_avoid: -200, score_neutral: 0, early_round_bonus: 3,
  lower_standing_bonus: 0.3, repeat_avoid_multiplier: 2, avoid_penalty_scaling: 1, avoid_penalty_formula: "arccot_norm",
};

function config(values: Partial<OptimizerValues> = {}, isDefault = true): TournamentOptimizerConfig {
  return { values: { ...defaults, ...values }, is_default: isDefault, defaults };
}

/** The server: GET answers with `stored`; PUT stores the body; DELETE goes back to defaults. */
let stored: TournamentOptimizerConfig;
/** Per "METHOD path", an error to throw instead. */
let failures: Record<string, Error>;

beforeEach(() => {
  mockFetch.mockReset();
  mockNotifyError.mockReset();
  mockNotifySuccess.mockReset();
  stored = config();
  failures = {};
  mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
    const key = `${init?.method ?? "GET"} ${path}`;
    if (key in failures) throw failures[key];
    if (key === `GET ${PATH}`) return stored as never;
    if (key === `PUT ${PATH}`) {
      stored = config(JSON.parse(init!.body as string), false);
      return stored as never;
    }
    if (key === `DELETE ${PATH}`) {
      stored = config();
      return stored as never;
    }
    throw new Error(`unexpected ${key}`);
  });
});

function field(name: string) {
  return screen.getByRole("textbox", { name });
}

function calls(key: string) {
  return mockFetch.mock.calls.filter(([path, init]) => `${init?.method ?? "GET"} ${path}` === key);
}

async function renderCard() {
  const user = userEvent.setup();
  renderWithProviders(<TournamentOptimizerCard tournamentId="t1" />);
  await screen.findByRole("textbox", { name: "score_want" });
  return user;
}

describe("TournamentOptimizerCard", () => {
  it("shows the stored values and the 'Standard' badge", async () => {
    stored = config({ score_want: 9 });
    stored.is_default = true;
    await renderCard();

    expect(screen.getByText(texts.title)).toBeInTheDocument();
    expect(screen.getByText(texts.badgeDefault)).toBeInTheDocument();
    expect(screen.queryByText(texts.badgeCustom)).not.toBeInTheDocument();
    expect(screen.getByText(texts.appliesNext)).toBeInTheDocument();
    expect(field("score_want")).toHaveValue("9");
    expect(screen.queryByRole("button", { name: texts.resetToDefault })).not.toBeInTheDocument();
  });

  it("saves only after a change", async () => {
    const user = await renderCard();
    const save = screen.getByRole("button", { name: texts.save });
    expect(save).toBeDisabled();

    await user.clear(field("score_want"));
    await user.type(field("score_want"), "7");
    expect(save).toBeEnabled();
    await user.click(save);

    await waitFor(() => expect(calls(`PUT ${PATH}`)).toHaveLength(1));
    expect(JSON.parse(calls(`PUT ${PATH}`)[0][1]!.body as string)).toEqual({ ...defaults, score_want: 7 });
    expect(await screen.findByText(texts.badgeCustom)).toBeInTheDocument();
    expect(mockNotifySuccess).toHaveBeenCalledWith(texts.saved);
    expect(field("score_want")).toHaveValue("7");
    await waitFor(() => expect(save).toBeDisabled());
  });

  it("does not save an emptied field", async () => {
    const user = await renderCard();
    const save = screen.getByRole("button", { name: texts.save });

    await user.type(field("score_want"), "1");
    expect(save).toBeEnabled();
    await user.clear(field("score_want"));

    expect(save).toBeDisabled();
    await user.click(save);
    expect(calls(`PUT ${PATH}`)).toHaveLength(0);
  });

  it("resets to defaults after confirming", async () => {
    stored = config({ score_want: 9, avoid_penalty_formula: "linear" }, false);
    const user = await renderCard();
    expect(screen.getByText(texts.badgeCustom)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: texts.resetToDefault }));
    let dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(texts.resetConfirm)).toBeInTheDocument();
    await user.click(within(dialog).getByRole("button", { name: de.common.cancel }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(calls(`DELETE ${PATH}`)).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: texts.resetToDefault }));
    dialog = await screen.findByRole("dialog");
    await user.click(within(dialog).getByRole("button", { name: texts.reset }));

    await waitFor(() => expect(calls(`DELETE ${PATH}`)).toHaveLength(1));
    await waitFor(() => expect(field("score_want")).toHaveValue("5"));
    expect(screen.getByRole("textbox", { name: "avoid_penalty_formula" })).toHaveValue(
      `${de.optimizerConfig.formula.arccot_norm} ${texts.defaultSuffix}`,
    );
    expect(await screen.findByText(texts.badgeDefault)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: texts.resetToDefault })).not.toBeInTheDocument();
    expect(mockNotifySuccess).toHaveBeenCalledWith(texts.saved);
  });

  it("drops text left in a field once the values are reset", async () => {
    stored = config({ score_want: 5.5 }, false);
    const user = await renderCard();

    // "5." is a 5 on its way to a decimal; the reset to the default 5 must not leave it standing.
    await user.clear(field("score_want"));
    await user.type(field("score_want"), "5.");
    await user.click(screen.getByRole("button", { name: texts.resetToDefault }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: texts.reset }));

    await waitFor(() => expect(calls(`DELETE ${PATH}`)).toHaveLength(1));
    await waitFor(() => expect(field("score_want")).toHaveValue("5"));
  });

  it("shows a server rejection and keeps the input", async () => {
    failures[`PUT ${PATH}`] = new ApiError(422, "score_avoid: Input should be less than or equal to 0");
    const user = await renderCard();

    await user.clear(field("score_avoid"));
    await user.type(field("score_avoid"), "5");
    await user.click(screen.getByRole("button", { name: texts.save }));

    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith("score_avoid: höchstens 0"));
    expect(field("score_avoid")).toHaveValue("5");
    expect(screen.getByRole("button", { name: texts.save })).toBeEnabled();
    expect(mockNotifySuccess).not.toHaveBeenCalled();
  });

  it("keeps the dialog open when the reset fails", async () => {
    stored = config({ score_want: 9 }, false);
    failures[`DELETE ${PATH}`] = new TypeError("Failed to fetch");
    const user = await renderCard();

    await user.click(screen.getByRole("button", { name: texts.resetToDefault }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: texts.reset }));

    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith(`${texts.saveFailed}: ${de.errors.noConnection}`));
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(field("score_want")).toHaveValue("9");
  });

  it("locks the buttons while a save is running", async () => {
    let finish!: (value: unknown) => void;
    const base = mockFetch.getMockImplementation()!;
    mockFetch.mockImplementation(async (path: string, init?: RequestInit) => {
      if (init?.method === "PUT") {
        await new Promise((resolve) => { finish = resolve; });
      }
      return base(path, init);
    });
    stored = config({ score_want: 9 }, false);
    const user = await renderCard();

    await user.clear(field("score_want"));
    await user.type(field("score_want"), "7");
    await user.click(screen.getByRole("button", { name: texts.save }));

    await waitFor(() => expect(calls(`PUT ${PATH}`)).toHaveLength(1));
    expect(screen.getByRole("button", { name: texts.save })).toBeDisabled();
    expect(screen.getByRole("button", { name: texts.resetToDefault })).toBeDisabled();
    finish(undefined);
    await waitFor(() => expect(mockNotifySuccess).toHaveBeenCalled());
  });

  it("shows a load failure in the card", async () => {
    failures[`GET ${PATH}`] = new ApiError(500, null);
    renderWithProviders(<TournamentOptimizerCard tournamentId="t1" />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(texts.loadFailed);
    expect(screen.queryByRole("textbox", { name: "score_want" })).not.toBeInTheDocument();
  });
});

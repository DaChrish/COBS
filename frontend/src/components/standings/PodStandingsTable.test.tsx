import { act, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PodStandingsEntry } from "../../api/types";
import i18n from "../../i18n";
import { renderWithProviders } from "../../test/render";
import { formatPercent, PodStandingsTable } from "./PodStandingsTable";

const mobile = vi.hoisted(() => ({ value: false }));
vi.mock("../../hooks/useIsMobile", () => ({ useIsMobile: () => mobile.value }));

afterEach(() => {
  mobile.value = false;
});

function entry(overrides: Partial<PodStandingsEntry>): PodStandingsEntry {
  return {
    player_id: "p",
    username: "p",
    match_points: 0,
    match_wins: 0,
    match_losses: 0,
    match_draws: 0,
    game_wins: 0,
    game_losses: 0,
    omw_percent: 0.33,
    gw_percent: 0.33,
    ogw_percent: 0.33,
    dropped: false,
    rank: 1,
    ...overrides,
  };
}

const MAX = entry({
  player_id: "max", username: "max", rank: 1, match_points: 6, match_wins: 2,
  game_wins: 4, omw_percent: 0.6667, gw_percent: 1, ogw_percent: 0.3333,
});

function row(name: string) {
  return screen.getByText(name).closest("tr")!;
}

function cells(tr: HTMLElement) {
  return within(tr).getAllByRole("cell").map((c) => c.textContent);
}

describe("PodStandingsTable", () => {
  it("shows rank, record and percentages", () => {
    renderWithProviders(<PodStandingsTable entries={[MAX]} />);

    expect(cells(row("max"))).toEqual(["1", "max", "6", "2-0-0", "66.7%", "100.0%", "33.3%"]);
    expect(screen.getByText("Pkt.")).toBeInTheDocument();
    expect(screen.getByText("S-N-U")).toBeInTheDocument();
    expect(screen.getByText("OMW%")).toBeInTheDocument();
  });

  it("shares a rank on a full tie", () => {
    const entries = [
      entry({ player_id: "a", username: "a", rank: 1, match_wins: 1 }),
      entry({ player_id: "b", username: "b", rank: 2, match_draws: 1 }),
      entry({ player_id: "c", username: "c", rank: 2, match_draws: 1 }),
      entry({ player_id: "d", username: "d", rank: 4, match_losses: 1 }),
    ];
    renderWithProviders(<PodStandingsTable entries={entries} />);

    expect(["a", "b", "c", "d"].map((n) => cells(row(n))[0])).toEqual(["1", "2", "2", "4"]);
  });

  it("marks a dropped player", () => {
    const entries = [MAX, entry({ player_id: "eva", username: "eva", rank: 2, match_losses: 2, dropped: true })];
    renderWithProviders(<PodStandingsTable entries={entries} />);

    const eva = row("eva");
    expect(within(eva).getByText("Drop")).toBeInTheDocument();
    expect(eva).toHaveStyle({ opacity: "0.6" });
    expect(within(row("max")).queryByText("Drop")).not.toBeInTheDocument();
    expect(row("max")).not.toHaveStyle({ opacity: "0.6" });
  });

  it("highlights the own row", () => {
    const entries = [MAX, entry({ player_id: "eva", username: "eva", rank: 2, match_losses: 2 })];
    renderWithProviders(<PodStandingsTable entries={entries} highlightPlayerId="eva" />);

    expect(row("eva").getAttribute("style")).toContain("var(--mantine-color-blue-light)");
    expect(row("max").getAttribute("style") ?? "").not.toContain("blue-light");
  });

  it("shows dashes and a hint without results", () => {
    const entries = [
      entry({ player_id: "a", username: "a" }),
      entry({ player_id: "b", username: "b" }),
    ];
    renderWithProviders(<PodStandingsTable entries={entries} />);

    expect(screen.getByText("Noch keine Ergebnisse in diesem Pod.")).toBeInTheDocument();
    expect(screen.queryByText("33.0%")).not.toBeInTheDocument();
    expect(cells(row("a")).slice(4)).toEqual(["–", "–", "–"]);
    expect(cells(row("b")).slice(4)).toEqual(["–", "–", "–"]);
  });

  it("shows no hint for a pod without players", () => {
    renderWithProviders(<PodStandingsTable entries={[]} />);

    expect(screen.queryByText("Noch keine Ergebnisse in diesem Pod.")).not.toBeInTheDocument();
  });

  it("shows dashes for a dropped player without a match", () => {
    const entries = [MAX, entry({ player_id: "eva", username: "eva", rank: 2, dropped: true })];
    renderWithProviders(<PodStandingsTable entries={entries} />);

    const eva = row("eva");
    expect(cells(eva).slice(4)).toEqual(["–", "–", "–"]);
    expect(within(eva).getByText("Drop")).toBeInTheDocument();
    expect(screen.queryByText("Noch keine Ergebnisse in diesem Pod.")).not.toBeInTheDocument();
  });

  it("uses whole numbers on a phone", () => {
    mobile.value = true;
    renderWithProviders(<PodStandingsTable entries={[MAX]} />);

    expect(cells(row("max")).slice(4)).toEqual(["67", "100", "33"]);
    expect(screen.queryByText("66.7%")).not.toBeInTheDocument();
    expect(screen.getByText("OMW")).toBeInTheDocument();
    expect(screen.queryByText("OMW%")).not.toBeInTheDocument();
  });
});

describe("PodStandingsTable record column", () => {
  const EVA = entry({ player_id: "eva", username: "eva", rank: 2, match_wins: 1, match_losses: 2, match_points: 3 });

  /** The record header and eva's record, read from the same column. */
  function recordColumn() {
    const headers = screen.getAllByRole("columnheader").map((h) => h.textContent);
    const index = headers.findIndex((h) => /^[SW]-/.test(h ?? ""));
    return { header: headers[index], value: cells(row("eva"))[index] };
  }

  it("names wins, losses and draws in the order of the values (de)", () => {
    renderWithProviders(<PodStandingsTable entries={[EVA]} />);

    // 1 win, 2 losses, 0 draws: Siege-Niederlagen-Unentschieden.
    expect(recordColumn()).toEqual({ header: "S-N-U", value: "1-2-0" });
  });

  it("names wins, losses and draws in the order of the values (en)", async () => {
    await act(async () => {
      await i18n.changeLanguage("en");
    });
    renderWithProviders(<PodStandingsTable entries={[EVA]} />);

    expect(recordColumn()).toEqual({ header: "W-L-D", value: "1-2-0" });
  });
});

describe("PodStandingsTable on a phone", () => {
  it("keeps every header on one line and the name narrow", () => {
    mobile.value = true;
    const long = entry({ player_id: "x", username: "abcdefghijklmnopqrst", match_losses: 2, dropped: true });
    renderWithProviders(<PodStandingsTable entries={[long]} />);

    const headers = screen.getAllByRole("columnheader");
    expect(headers).toHaveLength(7);
    for (const header of headers) expect(header).toHaveStyle({ whiteSpace: "nowrap" });
    expect(screen.getByText("abcdefghijklmnopqrst").getAttribute("style")).toContain("max-width: calc(5.625rem");
    expect(screen.getByRole("table").getAttribute("style")).toContain("--table-horizontal-spacing: calc(0.25rem");
  });

  it("lets the drop badge wrap below a long name", () => {
    mobile.value = true;
    const long = entry({ player_id: "x", username: "abcdefghijklmnopqrst", match_losses: 2, dropped: true });
    renderWithProviders(<PodStandingsTable entries={[long]} />);

    const name = screen.getByText("abcdefghijklmnopqrst");
    const group = name.closest(".mantine-Group-root") as HTMLElement;
    expect(group.getAttribute("style")).toContain("--group-wrap: wrap");
    expect(within(group).getByText("Drop")).toBeInTheDocument();
  });
});

describe("formatPercent", () => {
  it("rounds to one decimal with a percent sign, or to a whole number when compact", () => {
    expect(formatPercent(0.6667, false)).toBe("66.7%");
    expect(formatPercent(0.6667, true)).toBe("67");
  });
});

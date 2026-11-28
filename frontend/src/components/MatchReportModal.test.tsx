import { act, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "../api/client";
import de from "../i18n/de.json";
import { renderWithProviders } from "../test/render";
import { MatchReportModal } from "./MatchReportModal";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (err: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function renderModal(onSubmit: (myWins: number, oppWins: number) => Promise<void>) {
  const onClose = vi.fn();
  renderWithProviders(
    <MatchReportModal opened onClose={onClose} opponentName="eva" onSubmit={onSubmit} />,
  );
  return { onClose, user: userEvent.setup() };
}

function plus(label: string) {
  return screen.getByRole("button", { name: `${label} erhöhen` });
}

/** The counter's current value, next to its buttons. */
function counterValue(label: string) {
  return within(plus(label).parentElement!).getByText(/^\d+$/).textContent;
}

async function enterScore(user: ReturnType<typeof userEvent.setup>, mine: number, theirs: number) {
  for (let i = 0; i < mine; i++) await user.click(plus(de.matchReport.myWins));
  for (let i = 0; i < theirs; i++) await user.click(plus(de.matchReport.opponentWins));
}

describe("MatchReportModal", () => {
  it("does not let a side go above 2 wins", async () => {
    const { user } = renderModal(vi.fn());

    await enterScore(user, 2, 2);
    expect(plus(de.matchReport.myWins)).toBeDisabled();
    expect(plus(de.matchReport.opponentWins)).toBeDisabled();
    await user.click(plus(de.matchReport.myWins));
    expect(counterValue(de.matchReport.myWins)).toBe("2");
    expect(counterValue(de.matchReport.opponentWins)).toBe("2");
  });

  it("cannot submit 2-2", async () => {
    const { user } = renderModal(vi.fn());

    await enterScore(user, 2, 2);
    expect(screen.getByRole("button", { name: de.matchReport.next })).toBeDisabled();

    await user.click(screen.getByRole("button", { name: `${de.matchReport.opponentWins} verringern` }));
    expect(screen.getByRole("button", { name: de.matchReport.next })).toBeEnabled();
  });

  it("still cannot submit 0-0", () => {
    renderModal(vi.fn());

    expect(screen.getByRole("button", { name: de.matchReport.next })).toBeDisabled();
  });

  it("locks the submit button while the report is being sent", async () => {
    const send = deferred<void>();
    const onSubmit = vi.fn(() => send.promise);
    const { user, onClose } = renderModal(onSubmit);
    await enterScore(user, 2, 1);
    await user.click(screen.getByRole("button", { name: de.matchReport.next }));

    const confirm = screen.getByRole("button", { name: de.matchReport.confirm });
    await user.click(confirm);
    expect(confirm).toBeDisabled();
    expect(confirm).toHaveAttribute("data-loading", "true");
    expect(screen.getByRole("button", { name: de.matchReport.back })).toBeDisabled();
    await user.click(confirm);
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(onSubmit).toHaveBeenCalledWith(2, 1);
    expect(onClose).not.toHaveBeenCalled();

    await act(async () => send.resolve());
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  it("stays open with the entered score and shows the server message when the report is rejected", async () => {
    const onSubmit = vi.fn().mockRejectedValueOnce(new ApiError(400, "Ergebnis 2-2 ist ungültig"));
    const { user, onClose } = renderModal(onSubmit);
    await enterScore(user, 2, 1);
    await user.click(screen.getByRole("button", { name: de.matchReport.next }));
    await user.click(screen.getByRole("button", { name: de.matchReport.confirm }));

    expect(await screen.findByText("Ergebnis 2-2 ist ungültig")).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByText("2 - 1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: de.matchReport.confirm })).toBeEnabled();

    // Back to the counters: the entered values are still there.
    await user.click(screen.getByRole("button", { name: de.matchReport.back }));
    expect(counterValue(de.matchReport.myWins)).toBe("2");
    expect(counterValue(de.matchReport.opponentWins)).toBe("1");
  });

  it("names the missing connection when the server cannot be reached", async () => {
    const onSubmit = vi.fn().mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const { user, onClose } = renderModal(onSubmit);
    await enterScore(user, 1, 0);
    await user.click(screen.getByRole("button", { name: de.matchReport.next }));
    await user.click(screen.getByRole("button", { name: de.matchReport.confirm }));

    expect(await screen.findByText(`${de.matchReport.failed}: ${de.errors.noConnection}`)).toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByText("1 - 0")).toBeInTheDocument();
  });

  it("explains a server outage instead of showing \"HTTP 502\"", async () => {
    const onSubmit = vi.fn().mockRejectedValueOnce(new ApiError(502, null));
    const { user } = renderModal(onSubmit);
    await enterScore(user, 1, 0);
    await user.click(screen.getByRole("button", { name: de.matchReport.next }));
    await user.click(screen.getByRole("button", { name: de.matchReport.confirm }));

    expect(await screen.findByText(`${de.matchReport.failed}: ${de.errors.serverUnavailable}`)).toBeInTheDocument();
    expect(screen.queryByText(/HTTP 502/)).not.toBeInTheDocument();
  });

  it("closes after a successful report", async () => {
    const onSubmit = vi.fn().mockResolvedValueOnce(undefined);
    const { user, onClose } = renderModal(onSubmit);
    await enterScore(user, 0, 2);
    await user.click(screen.getByRole("button", { name: de.matchReport.next }));
    await user.click(screen.getByRole("button", { name: de.matchReport.confirm }));

    expect(onSubmit).toHaveBeenCalledWith(0, 2);
    expect(onClose).toHaveBeenCalledTimes(1);
  });
  it("ignores closing while the report is being sent", async () => {
    const send = deferred<void>();
    const { user, onClose } = renderModal(vi.fn(() => send.promise));
    await enterScore(user, 1, 0);
    await user.click(screen.getByRole("button", { name: de.matchReport.next }));
    await user.click(screen.getByRole("button", { name: de.matchReport.confirm }));

    await user.keyboard("{Escape}");
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByText("1 - 0")).toBeInTheDocument();

    await act(async () => send.resolve());
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does not keep an old error when reopened for another match", async () => {
    const onSubmit = vi.fn().mockRejectedValueOnce(new ApiError(400, "Match ist bereits gemeldet"));
    const onClose = vi.fn();
    const user = userEvent.setup();
    const modal = (opened: boolean, opponentName: string) => (
      <MatchReportModal opened={opened} onClose={onClose} opponentName={opponentName} onSubmit={onSubmit} />
    );
    const { rerender } = renderWithProviders(modal(true, "eva"));
    await enterScore(user, 2, 1);
    await user.click(screen.getByRole("button", { name: de.matchReport.next }));
    await user.click(screen.getByRole("button", { name: de.matchReport.confirm }));
    await screen.findByText("Match ist bereits gemeldet");

    // The page closes the dialog itself (e.g. the match shows up as reported).
    rerender(modal(false, "eva"));
    rerender(modal(true, "tom"));

    expect(await screen.findByText("vs. tom")).toBeInTheDocument();
    expect(screen.queryByText("Match ist bereits gemeldet")).not.toBeInTheDocument();
    expect(counterValue(de.matchReport.myWins)).toBe("0");
    expect(counterValue(de.matchReport.opponentWins)).toBe("0");
  });
});

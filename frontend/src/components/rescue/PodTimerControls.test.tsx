import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch } from "../../api/client";
import type { Pod } from "../../api/types";
import de from "../../i18n/de.json";
import { renderWithProviders } from "../../test/render";
import { notifyError } from "../../utils/notify";
import { PodTimerControls } from "./PodTimerControls";

vi.mock("../../api/client", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../../api/client")>();
  return { ...actual, apiFetch: vi.fn() };
});
vi.mock("../../utils/notify", () => ({ notifyError: vi.fn(), notifySuccess: vi.fn() }));

const mockFetch = vi.mocked(apiFetch);
const mockNotifyError = vi.mocked(notifyError);

function makePod(overrides: Partial<Pod> = {}): Pod {
  return {
    id: "p1", pod_number: 1, pod_size: 8, cube_name: "Vintage", cube_id: "c1",
    timer_ends_at: new Date(Date.now() + 600_000).toISOString(), timer_paused_remaining: null,
    players: [],
    ...overrides,
  };
}

function renderControls(pod: Pod) {
  const onChanged = vi.fn().mockResolvedValue(undefined);
  const onCancel = vi.fn();
  const { unmount } = renderWithProviders(
    <PodTimerControls tournamentId="t1" pod={pod} onChanged={onChanged} onCancel={onCancel} />,
  );
  return { onChanged, onCancel, unmount, user: userEvent.setup() };
}

const BUTTONS = ["5 Minuten weniger", "1 Minute weniger", "1 Minute mehr", "5 Minuten mehr", "Pause", "Abbrechen"];

beforeEach(() => {
  mockFetch.mockReset();
  mockNotifyError.mockReset();
});

describe("PodTimerControls", () => {
  it("adjusts by the chosen minutes", async () => {
    mockFetch.mockResolvedValue({});
    const { onChanged, user } = renderControls(makePod());

    await user.click(screen.getByRole("button", { name: "5 Minuten mehr" }));

    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/pods/p1/timer/adjust", {
      method: "POST",
      body: JSON.stringify({ minutes: 5 }),
    });

    await user.click(screen.getByRole("button", { name: "5 Minuten weniger" }));
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(2));
    expect(mockFetch).toHaveBeenLastCalledWith("/tournaments/t1/pods/p1/timer/adjust", {
      method: "POST",
      body: JSON.stringify({ minutes: -5 }),
    });
  });

  it("pauses a running and resumes a paused timer", async () => {
    mockFetch.mockResolvedValue({});
    const running = renderControls(makePod());

    expect(screen.queryByRole("button", { name: "Weiter" })).not.toBeInTheDocument();
    await running.user.click(screen.getByRole("button", { name: "Pause" }));
    await waitFor(() => expect(running.onChanged).toHaveBeenCalledTimes(1));
    expect(mockFetch).toHaveBeenCalledWith("/tournaments/t1/pods/p1/timer/pause", { method: "POST" });
    running.unmount();

    const paused = renderControls(makePod({ timer_ends_at: null, timer_paused_remaining: 300 }));

    expect(screen.queryByRole("button", { name: "Pause" })).not.toBeInTheDocument();
    await paused.user.click(screen.getByRole("button", { name: "Weiter" }));
    await waitFor(() => expect(paused.onChanged).toHaveBeenCalledTimes(1));
    expect(mockFetch).toHaveBeenLastCalledWith("/tournaments/t1/pods/p1/timer/resume", { method: "POST" });
  });

  it("shows a paused timer frozen, also below zero", () => {
    renderControls(makePod({ timer_ends_at: null, timer_paused_remaining: -125 }));

    expect(screen.getByText("-2:05")).toBeInTheDocument();
    expect(screen.getByText(de.timer.paused)).toBeInTheDocument();
  });

  it("opens the cancel dialog through onCancel", async () => {
    const { onCancel, user } = renderControls(makePod());

    await user.click(screen.getByRole("button", { name: "Abbrechen" }));

    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(mockFetch).not.toHaveBeenCalled();
  });

  it("locks the buttons while a request runs", async () => {
    let finish!: () => void;
    mockFetch.mockReturnValue(new Promise((resolve) => { finish = () => resolve({}); }));
    const { onChanged, user } = renderControls(makePod());

    await user.click(screen.getByRole("button", { name: "1 Minute mehr" }));

    for (const name of BUTTONS) {
      expect(screen.getByRole("button", { name })).toBeDisabled();
    }
    await user.click(screen.getByRole("button", { name: "1 Minute weniger" }));
    expect(mockFetch).toHaveBeenCalledTimes(1);

    finish();
    await waitFor(() => expect(onChanged).toHaveBeenCalledTimes(1));
    await waitFor(() => {
      for (const name of BUTTONS) {
        expect(screen.getByRole("button", { name })).toBeEnabled();
      }
    });
  });

  it("reports a failed action", async () => {
    mockFetch.mockRejectedValue(new ApiError(400, "Kein Timer gesetzt"));
    const { onChanged, user } = renderControls(makePod());

    await user.click(screen.getByRole("button", { name: "1 Minute mehr" }));

    await waitFor(() => expect(mockNotifyError).toHaveBeenCalledWith(de.errors.server.noTimer));
    expect(onChanged).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "1 Minute mehr" })).toBeEnabled();
  });

  it("names the action when the request did not reach the server", async () => {
    mockFetch.mockRejectedValue(new TypeError("Failed to fetch"));
    const { user } = renderControls(makePod());

    await user.click(screen.getByRole("button", { name: "Pause" }));

    await waitFor(() => expect(mockNotifyError)
      .toHaveBeenCalledWith(`${de.timer.actionFailed}: ${de.errors.noConnection}`));
  });
});

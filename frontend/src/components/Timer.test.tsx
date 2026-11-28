import { act, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { renderWithProviders } from "../test/render";
import { Timer } from "./Timer";

const NOW = Date.parse("2026-11-28T12:00:00Z");

describe("Timer", () => {
  it("shows a paused timer frozen with 'Pausiert'", () => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW);
    renderWithProviders(<Timer endsAt={null} pausedRemaining={-125} />);

    expect(screen.getByText("-2:05")).toBeInTheDocument();
    expect(screen.getByText("Pausiert")).toBeInTheDocument();

    act(() => { vi.advanceTimersByTime(5000); });
    expect(screen.getByText("-2:05")).toBeInTheDocument();
  });

  it("counts below zero after expiry", () => {
    vi.useFakeTimers();
    vi.setSystemTime(NOW);
    renderWithProviders(<Timer endsAt={new Date(NOW - 65_000).toISOString()} />);

    expect(screen.getByText("-1:05")).toBeInTheDocument();
    expect(screen.queryByText("Pausiert")).not.toBeInTheDocument();

    act(() => { vi.advanceTimersByTime(2000); });
    expect(screen.getByText("-1:07")).toBeInTheDocument();
  });

  it("shows nothing without a timer", () => {
    renderWithProviders(<Timer endsAt={null} pausedRemaining={null} />);
    expect(screen.queryByText(/\d:\d\d/)).not.toBeInTheDocument();
  });
});

import { act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderHookWithProviders } from "../test/render";
import { useWebSocket, type WSEvent } from "./useWebSocket";

/** Stands in for the browser WebSocket; the test drives its events. */
class FakeSocket {
  static instances: FakeSocket[] = [];
  onopen: ((ev: Event) => void) | null = null;
  onclose: ((ev: Event) => void) | null = null;
  onerror: ((ev: Event) => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  closed = false;
  // Handlers as set by the hook, so a test can fire events the hook detached from.
  private seen: Pick<FakeSocket, "onopen" | "onclose" | "onmessage"> | null = null;

  constructor(public url: string) {
    FakeSocket.instances.push(this);
  }

  close() {
    this.remember();
    this.closed = true;
  }

  open() {
    this.remember();
    act(() => this.seen!.onopen?.(new Event("open")));
  }

  /** The connection closes without the hook asking for it. */
  drop() {
    this.remember();
    this.closed = true;
    act(() => this.seen!.onclose?.(new Event("close")));
  }

  receive(data: string) {
    this.remember();
    act(() => this.seen!.onmessage?.({ data }));
  }

  private remember() {
    if (!this.seen) {
      this.seen = { onopen: this.onopen, onclose: this.onclose, onmessage: this.onmessage };
    }
  }
}

function sockets() {
  return FakeSocket.instances;
}

function last() {
  return sockets()[sockets().length - 1];
}

function openSockets() {
  return sockets().filter((s) => !s.closed).length;
}

function setVisibility(state: "visible" | "hidden") {
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
  act(() => {
    document.dispatchEvent(new Event("visibilitychange"));
  });
}

function advance(ms: number) {
  act(() => {
    vi.advanceTimersByTime(ms);
  });
}

function setup(tournamentId: string | undefined = "t1") {
  const onEvent = vi.fn<(event: WSEvent) => void>();
  const hook = renderHookWithProviders(
    ({ id }: { id: string | undefined }) => useWebSocket(id, onEvent),
    { initialProps: { id: tournamentId } },
  );
  return { ...hook, onEvent };
}

function reconnects(onEvent: ReturnType<typeof setup>["onEvent"]) {
  return onEvent.mock.calls.filter(([e]) => e.event === "reconnected").length;
}

beforeEach(() => {
  FakeSocket.instances = [];
  vi.stubGlobal("WebSocket", FakeSocket);
  vi.useFakeTimers();
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => "visible" });
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("useWebSocket", () => {
  it("passes parsed events to the handler", () => {
    vi.spyOn(console, "warn").mockImplementation(() => {});
    const { onEvent } = setup();
    expect(sockets()).toHaveLength(1);
    expect(last().url).toMatch(/\/api\/ws\/tournaments\/t1$/);
    last().open();

    last().receive(JSON.stringify({ event: "match_reported", data: { draft_id: "d1" } }));
    last().receive("not json");

    expect(onEvent).toHaveBeenCalledTimes(1);
    expect(onEvent).toHaveBeenCalledWith({ event: "match_reported", data: { draft_id: "d1" } });
  });

  it("does not swallow an error thrown by the handler", () => {
    const { onEvent } = setup();
    onEvent.mockImplementation(() => {
      throw new Error("handler broke");
    });
    last().open();

    expect(() => last().receive(JSON.stringify({ event: "match_reported", data: {} }))).toThrow("handler broke");
  });

  it("ignores a message that is not valid JSON", () => {
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    const { onEvent } = setup();
    last().open();

    last().receive("not json");

    expect(onEvent).not.toHaveBeenCalled();
    expect(warn).toHaveBeenCalledTimes(1);
    expect(sockets()).toHaveLength(1);
    expect(last().closed).toBe(false);

    last().receive(JSON.stringify({ event: "match_reported", data: { draft_id: "d1" } }));
    expect(onEvent).toHaveBeenCalledWith({ event: "match_reported", data: { draft_id: "d1" } });
  });

  it("reconnects after 1s, then 2s, then 4s, capped at 30s", () => {
    setup();
    last().open();
    last().drop();

    const expected = [1000, 2000, 4000, 8000, 16000, 30000, 30000];
    for (const [i, delay] of expected.entries()) {
      advance(delay - 1);
      expect(sockets()).toHaveLength(i + 1);
      advance(1);
      expect(sockets()).toHaveLength(i + 2);
      // The attempt fails before it is ever open.
      last().drop();
    }
  });

  it("resets the delay after a successful connection", () => {
    setup();
    last().drop();
    advance(1000);
    last().drop();
    advance(2000);
    last().drop();
    advance(4000);
    expect(sockets()).toHaveLength(4);

    last().open();
    last().drop();
    advance(999);
    expect(sockets()).toHaveLength(4);
    advance(1);
    expect(sockets()).toHaveLength(5);
  });

  it("emits 'reconnected' after a reconnect but not after the first connect", () => {
    const { onEvent } = setup();
    last().open();
    expect(reconnects(onEvent)).toBe(0);

    last().drop();
    advance(1000);
    expect(reconnects(onEvent)).toBe(0);
    last().open();
    expect(reconnects(onEvent)).toBe(1);
    expect(onEvent).toHaveBeenLastCalledWith({ event: "reconnected", data: {} });

    last().drop();
    advance(1000);
    last().open();
    expect(reconnects(onEvent)).toBe(2);
  });

  it("emits 'reconnected' when only a later attempt than the first one succeeds", () => {
    const { onEvent } = setup();
    last().drop();
    advance(1000);
    last().open();

    expect(reconnects(onEvent)).toBe(1);
  });

  it("reconnects at once when the tab becomes visible", () => {
    setup();
    last().open();
    last().drop();
    expect(vi.getTimerCount()).toBe(1);

    setVisibility("hidden");
    expect(sockets()).toHaveLength(1);

    setVisibility("visible");
    expect(sockets()).toHaveLength(2);
    // The waiting timer is gone, it does not open a second connection later.
    expect(vi.getTimerCount()).toBeLessThanOrEqual(1);
    advance(1000);
    expect(sockets()).toHaveLength(2);
  });

  it("does nothing on visibility while the connection is open", () => {
    setup();
    last().open();

    setVisibility("hidden");
    setVisibility("visible");

    expect(sockets()).toHaveLength(1);
  });

  it("reconnects at once when the browser comes back online", () => {
    setup();
    last().open();
    last().drop();

    act(() => {
      window.dispatchEvent(new Event("online"));
    });

    expect(sockets()).toHaveLength(2);
  });

  it("never holds two connections at once", () => {
    setup();
    last().open();
    last().drop();
    expect(openSockets()).toBe(0);

    // Visible while the timer waits: connect now.
    setVisibility("visible");
    expect(sockets()).toHaveLength(2);
    // Visible and online again while that attempt is still running: nothing new.
    setVisibility("visible");
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    expect(sockets()).toHaveLength(2);
    // The old timer would have fired by now.
    advance(1000);
    expect(sockets()).toHaveLength(2);
    expect(openSockets()).toBe(1);

    last().open();
    setVisibility("visible");
    advance(60000);
    expect(sockets()).toHaveLength(2);
    expect(openSockets()).toBe(1);
  });

  it("replaces a connection that still looks open after the tab was hidden for a long time", () => {
    const { onEvent } = setup();
    const old = last();
    old.open();

    setVisibility("hidden");
    // A phone in standby: the clock moves on, timers do not fire.
    vi.setSystemTime(Date.now() + 15000);
    setVisibility("visible");

    expect(old.closed).toBe(true);
    expect(sockets()).toHaveLength(2);
    expect(openSockets()).toBe(1);
    expect(reconnects(onEvent)).toBe(0);
    last().open();
    expect(reconnects(onEvent)).toBe(1);
  });

  it("keeps the connection after a short time in the background", () => {
    const { onEvent } = setup();
    last().open();

    setVisibility("hidden");
    vi.setSystemTime(Date.now() + 14999);
    setVisibility("visible");

    expect(sockets()).toHaveLength(1);
    expect(last().closed).toBe(false);
    expect(reconnects(onEvent)).toBe(0);
  });

  it("ignores late events from the connection it replaced after a long time in the background", () => {
    const { onEvent } = setup();
    const old = last();
    old.open();
    setVisibility("hidden");
    vi.setSystemTime(Date.now() + 60000);
    setVisibility("visible");
    last().open();
    onEvent.mockClear();

    old.receive(JSON.stringify({ event: "match_reported", data: {} }));
    old.drop();
    advance(60000);

    expect(sockets()).toHaveLength(2);
    expect(openSockets()).toBe(1);
    expect(onEvent).not.toHaveBeenCalled();
  });

  it("still never holds two connections at once", () => {
    setup();
    last().open();
    setVisibility("hidden");
    vi.setSystemTime(Date.now() + 60000);
    setVisibility("visible");
    expect(sockets()).toHaveLength(2);
    expect(openSockets()).toBe(1);

    // Online and visible again while the replacement is still connecting.
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    setVisibility("visible");
    expect(sockets()).toHaveLength(2);

    // The replacement fails; online arrives while the retry timer waits.
    last().drop();
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    expect(sockets()).toHaveLength(3);
    advance(60000);
    expect(openSockets()).toBeLessThanOrEqual(1);
    // Every connection but the newest is closed.
    expect(sockets().slice(0, -1).every((s) => s.closed)).toBe(true);
  });

  it("gives up an attempt that hangs and tries again", () => {
    setup();
    const hanging = last();

    // Neither open nor close: after the connect timeout it is dropped.
    advance(10000);
    expect(hanging.closed).toBe(true);
    expect(openSockets()).toBe(0);
    advance(1000);
    expect(sockets()).toHaveLength(2);
    expect(openSockets()).toBe(1);
  });

  it("does not time out a connection that opened", () => {
    setup();
    last().open();

    advance(60000);

    expect(sockets()).toHaveLength(1);
    expect(last().closed).toBe(false);
  });

  it("ignores events from a connection it has already replaced", () => {
    const { rerender, onEvent } = setup("t1");
    const old = last();
    old.open();

    rerender({ id: "t2" });
    expect(old.closed).toBe(true);
    expect(sockets()).toHaveLength(2);
    expect(last().url).toMatch(/\/api\/ws\/tournaments\/t2$/);
    last().open();

    old.receive(JSON.stringify({ event: "match_reported", data: {} }));
    old.drop();
    advance(60000);

    expect(sockets()).toHaveLength(2);
    expect(onEvent).not.toHaveBeenCalled();
  });

  it("does not reconnect after unmount", () => {
    const { unmount } = setup();
    const socket = last();
    socket.open();
    socket.drop();
    expect(vi.getTimerCount()).toBe(1);

    unmount();

    expect(vi.getTimerCount()).toBe(0);
    setVisibility("visible");
    act(() => {
      window.dispatchEvent(new Event("online"));
    });
    advance(60000);
    expect(sockets()).toHaveLength(1);
  });

  it("closes the connection on unmount without reconnecting", () => {
    const { unmount } = setup();
    const socket = last();
    socket.open();

    unmount();
    expect(socket.closed).toBe(true);
    expect(vi.getTimerCount()).toBe(0);
    socket.drop();
    advance(60000);

    expect(sockets()).toHaveLength(1);
  });

  it("does not connect without a tournament id", () => {
    renderHookWithProviders(() => useWebSocket(undefined, vi.fn()));
    expect(sockets()).toHaveLength(0);
  });
});

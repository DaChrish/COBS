import { useEffect, useRef } from "react";

export interface WSEvent {
  event: string;
  data: Record<string, unknown>;
}

const FIRST_RETRY_MS = 1000;
const MAX_RETRY_MS = 30000;
// An attempt that neither opens nor closes in this time is given up.
const CONNECT_TIMEOUT_MS = 10000;
// After this long in the background (e.g. phone standby) an open-looking
// connection may be dead without the browser noticing, so it is replaced.
const STALE_AFTER_HIDDEN_MS = 15000;

/**
 * Keeps a live connection to the tournament's event stream.
 *
 * A connection that closes on its own is reopened after 1 s, then 2 s, 4 s, ...
 * up to 30 s; a successful connection resets the wait. When the tab becomes
 * visible or the browser comes back online, a missing connection is opened at
 * once; after at least 15 s in the background an open-looking connection is
 * replaced as well. Every connection after the first that opens emits
 * `{ event: "reconnected" }`, because events may have been missed meanwhile.
 * There is never more than one connection at a time.
 */
export function useWebSocket(
  tournamentId: string | undefined,
  onEvent: (event: WSEvent) => void
) {
  const onEventRef = useRef(onEvent);
  onEventRef.current = onEvent;

  useEffect(() => {
    if (!tournamentId) return;

    // No auth needed — WS endpoint accepts without authentication
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    const host = window.location.host;
    const url = `${protocol}//${host}/api/ws/tournaments/${tournamentId}`;

    let ws: WebSocket | null = null;
    let wsOpen = false;
    // When the tab was hidden; compared with the clock, since timers may have
    // been throttled meanwhile.
    let hiddenAt: number | null = document.visibilityState === "hidden" ? Date.now() : null;
    let attempts = 0;
    let delay = FIRST_RETRY_MS;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let connectTimer: ReturnType<typeof setTimeout> | null = null;

    // Detach first, so a late close or message of this socket does nothing.
    const discard = (socket: WebSocket) => {
      socket.onopen = null;
      socket.onclose = null;
      socket.onmessage = null;
      socket.onerror = null;
      socket.close();
    };

    const clearConnectTimer = () => {
      if (connectTimer !== null) clearTimeout(connectTimer);
      connectTimer = null;
    };

    const scheduleRetry = () => {
      if (retryTimer !== null) return;
      retryTimer = setTimeout(() => {
        retryTimer = null;
        connect();
      }, delay);
      delay = Math.min(delay * 2, MAX_RETRY_MS);
    };

    // The connection is gone without the hook asking for it.
    const lost = (socket: WebSocket) => {
      if (socket !== ws) return;
      clearConnectTimer();
      discard(socket);
      ws = null;
      wsOpen = false;
      scheduleRetry();
    };

    const connect = () => {
      if (ws) return;
      if (retryTimer !== null) clearTimeout(retryTimer);
      retryTimer = null;

      const isReconnect = attempts++ > 0;
      const socket = new WebSocket(url);
      ws = socket;
      wsOpen = false;
      connectTimer = setTimeout(() => lost(socket), CONNECT_TIMEOUT_MS);

      socket.onopen = () => {
        if (socket !== ws) return;
        clearConnectTimer();
        wsOpen = true;
        delay = FIRST_RETRY_MS;
        if (isReconnect) onEventRef.current({ event: "reconnected", data: {} });
      };
      socket.onmessage = (event) => {
        if (socket !== ws) return;
        let parsed: WSEvent;
        try {
          parsed = JSON.parse(event.data) as WSEvent;
        } catch {
          console.warn("Ignoring a live event that is not valid JSON:", event.data);
          return;
        }
        // Outside the try: an error in the page's handler must not be swallowed.
        onEventRef.current(parsed);
      };
      // Also fires when an attempt fails before it was ever open.
      socket.onclose = () => lost(socket);
    };

    // A phone in standby throttles timers, so do not wait for the retry timer.
    const onVisible = () => {
      if (document.visibilityState !== "visible") {
        hiddenAt ??= Date.now();
        return;
      }
      const longHidden = hiddenAt !== null && Date.now() - hiddenAt >= STALE_AFTER_HIDDEN_MS;
      hiddenAt = null;
      if (longHidden && ws && wsOpen) {
        // Replace it like on a tournament change; the new one emits "reconnected".
        clearConnectTimer();
        discard(ws);
        ws = null;
        wsOpen = false;
      }
      connect();
    };

    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("online", connect);
    connect();

    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("online", connect);
      if (retryTimer !== null) clearTimeout(retryTimer);
      retryTimer = null;
      clearConnectTimer();
      if (ws) discard(ws);
      ws = null;
    };
  }, [tournamentId]);
}

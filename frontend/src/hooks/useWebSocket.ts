import { useCallback, useEffect, useRef, useState } from "react";

type WsMessage = Record<string, unknown>;

function wsUrl() {
  const base = import.meta.env.VITE_API_URL || "";
  if (base.startsWith("http")) {
    const u = new URL(base);
    u.protocol = u.protocol === "https:" ? "wss:" : "ws:";
    u.pathname = "/ws/dashboard";
    u.search = "";
    return u.toString();
  }
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/ws/dashboard`;
}

export function useDashboardSocket(
  onMessage: (msg: WsMessage) => void,
  enabled: boolean = true
) {
  const [connected, setConnected] = useState(false);
  const wsRef = useRef<WebSocket | null>(null);
  const onMessageRef = useRef(onMessage);
  onMessageRef.current = onMessage;

  const connect = useCallback(() => {
    if (!enabled) return;
    const url = wsUrl();
    const ws = new WebSocket(url);
    wsRef.current = ws;
    ws.onopen = () => setConnected(true);
    ws.onclose = () => setConnected(false);
    ws.onerror = () => setConnected(false);
    ws.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data) as WsMessage;
        onMessageRef.current(data);
      } catch {
        /* ignore */
      }
    };
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    connect();
    const id = window.setInterval(() => {
      const w = wsRef.current;
      if (w && w.readyState === WebSocket.OPEN) w.send("ping");
    }, 25000);
    return () => {
      window.clearInterval(id);
      wsRef.current?.close();
      wsRef.current = null;
      setConnected(false);
    };
  }, [connect, enabled]);

  return { connected, reconnect: connect };
}

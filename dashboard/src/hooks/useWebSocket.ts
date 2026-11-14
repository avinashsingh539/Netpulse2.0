import { useEffect, useRef, useState, useCallback } from 'react';
import { getWebSocketUrl, getSessionToken, setSessionToken } from '../api/client';

export type ConnectionStatus = 'connecting' | 'connected' | 'disconnected' | 'error';

export interface UseWebSocketOptions {
  onMessage?: (event: { type: string; timestamp: string; payload: Record<string, unknown> }) => void;
  onDeviceStatusChange?: (payload: { agent_id: string; status: string; at: string }) => void;
  onConnect?: () => void;
  onDisconnect?: () => void;
}

export function useWebSocket(options: UseWebSocketOptions = {}) {
  const [status, setStatus] = useState<ConnectionStatus>('disconnected');
  const [lastMessage, setLastMessage] = useState<{ type: string; timestamp: string; payload: Record<string, unknown> } | null>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectAttempt = useRef(0);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const optionsRef = useRef(options);
  optionsRef.current = options;

  // Read token from localStorage on mount (preserved from prior login)
  const storedToken = typeof window !== 'undefined' ? localStorage.getItem('dashboard_session_token') : null;

  const connect = useCallback(() => {
    const token = getSessionToken() || storedToken;
    if (!token) {
      setStatus('disconnected');
      return;
    }

    // Also set it in the API client so REST requests include the token
    setSessionToken(token);

    const url = getWebSocketUrl();
    if (!url) return;

    // Avoid duplicate connections while one is already open or connecting.
    if (wsRef.current) return;

    setStatus('connecting');
    const ws = new WebSocket(url);
    wsRef.current = ws;

    ws.onopen = () => {
      setStatus('connected');
      reconnectAttempt.current = 0;
      optionsRef.current.onConnect?.();
    };

    ws.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data);
        setLastMessage(data);
        optionsRef.current.onMessage?.(data);
        if (data.type === 'device_status' && optionsRef.current.onDeviceStatusChange) {
          optionsRef.current.onDeviceStatusChange(data.payload as { agent_id: string; status: string; at: string });
        }
      } catch {
        // ignore malformed messages
      }
    };

    ws.onclose = (ev) => {
      setStatus('disconnected');
      wsRef.current = null;
      optionsRef.current.onDisconnect?.();
      // Do not reconnect when the dashboard session expired (4401); wait for a new token.
      if (ev.code === 4401) {
        setStatus('error');
        reconnectAttempt.current = 0;
        return;
      }
      // Reconnect with bounded exponential backoff.
      const delay = Math.min(30000, 1000 * Math.pow(2, reconnectAttempt.current));
      reconnectAttempt.current += 1;
      reconnectTimer.current = setTimeout(connect, delay);
    };

    ws.onerror = () => {
      setStatus('error');
    };
  }, []);

  const disconnect = useCallback(() => {
    if (reconnectTimer.current) {
      clearTimeout(reconnectTimer.current);
      reconnectTimer.current = null;
    }
    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    setStatus('disconnected');
  }, []);

  useEffect(() => {
    return () => {
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      if (wsRef.current) wsRef.current.close();
    };
  }, []);

  return { status, lastMessage, connect, disconnect };
}
import { useEffect, useRef, useCallback } from 'react';
import { getStreamUrl } from '../services/api';

export interface SSEHandlers {
  onLog?: (line: string) => void;
  onProgress?: (data: {
    current: number;
    total: number;
    verified?: number;
    flagged?: number;
    phase?: string;
  }) => void;
  onComplete?: (data: {
    total: number;
    verified: number;
    flagged: number;
    elapsed_seconds: number;
    run_id?: number | null;
  }) => void;
  onError?: (line: string) => void;
}

const RECONNECT_DELAY_MS = 5000;

export function useSSE(taskId: string | null, handlers: SSEHandlers) {
  const esRef = useRef<EventSource | null>(null);
  const handlersRef = useRef(handlers);
  handlersRef.current = handlers;
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  // Set to true after a terminal server event so we don't loop-reconnect
  const terminalRef = useRef(false);
  // Set to true when a network disconnect triggers onerror, cleared on onopen
  const wasReconnectingRef = useRef(false);

  const connect = useCallback(() => {
    if (!taskId) return;

    // Cancel any pending reconnect
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }

    if (esRef.current) {
      esRef.current.close();
    }

    terminalRef.current = false;
    const url = getStreamUrl(taskId);
    const es = new EventSource(url);
    esRef.current = es;

    es.onopen = () => {
      if (wasReconnectingRef.current) {
        handlersRef.current.onLog?.('✅ Подключение восстановлено');
        wasReconnectingRef.current = false;
      }
    };

    es.addEventListener('log', (e) => {
      try {
        const data = JSON.parse(e.data);
        handlersRef.current.onLog?.(data.line);
      } catch {}
    });

    es.addEventListener('progress', (e) => {
      try {
        const data = JSON.parse(e.data);
        handlersRef.current.onProgress?.(data);
      } catch {}
    });

    es.addEventListener('complete', (e) => {
      try {
        const data = JSON.parse(e.data);
        handlersRef.current.onComplete?.(data);
      } catch {}
      terminalRef.current = true;
      es.close();
      esRef.current = null;
    });

    // Server-sent named error event (task failed) — terminal, no reconnect
    es.addEventListener('error', (e: MessageEvent) => {
      // Network errors arrive without `data` — let onerror handle reconnect
      if (!e.data) return;

      try {
        const data = JSON.parse(e.data);
        handlersRef.current.onError?.(data.line);
      } catch {
        handlersRef.current.onError?.('Server error');
      }
      terminalRef.current = true;
      es.close();
      esRef.current = null;
    });

    // Native EventSource network error — reconnect after delay
    es.onerror = () => {
      if (terminalRef.current) return;
      es.close();
      esRef.current = null;
      wasReconnectingRef.current = true;
      handlersRef.current.onLog?.('🔄 Соединение прервано, переподключение через 5с...');
      reconnectTimerRef.current = setTimeout(() => {
        reconnectTimerRef.current = null;
        if (taskId) connect();
      }, RECONNECT_DELAY_MS);
    };
  }, [taskId]);

  useEffect(() => {
    terminalRef.current = false;
    connect();
    return () => {
      terminalRef.current = true; // prevent reconnect on unmount
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      esRef.current?.close();
      esRef.current = null;
    };
  }, [connect]);

  const disconnect = useCallback(() => {
    terminalRef.current = true;
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current);
      reconnectTimerRef.current = null;
    }
    esRef.current?.close();
    esRef.current = null;
  }, []);

  return { connect, disconnect };
}

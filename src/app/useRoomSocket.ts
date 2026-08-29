import { useEffect } from "react";
import { api, ApiError } from "./api";
import type { RoomView, Session, SocketFrame } from "./types";

const RECOVERY_MS = 5_000;

export function useRoomSocket(session: Session | undefined, onRoom: (room: RoomView) => void, onError: (message: string) => void, onExpired: () => void) {
  useEffect(() => {
    if (!session) return;
    let disposed = false;
    let expired = false;
    let socket: WebSocket | undefined;
    let reconnectTimer: number | undefined;
    let recoveryTimer: number | undefined;
    let attempts = 0;
    const stopRecovery = () => { if (recoveryTimer !== undefined) window.clearInterval(recoveryTimer); recoveryTimer = undefined; };
    const expire = () => { expired = true; stopRecovery(); if (reconnectTimer !== undefined) window.clearTimeout(reconnectTimer); onExpired(); };
    const recover = async () => {
      if (expired || socket?.readyState === WebSocket.OPEN) return;
      try { onRoom(await api.view(session)); }
      catch (cause) {
        if (cause instanceof ApiError && cause.code === "ROOM_NOT_FOUND") { expire(); return; }
        onError(cause instanceof Error ? cause.message : "방 상태를 불러오지 못했어요.");
      }
    };
    const startRecovery = () => { if (!expired && recoveryTimer === undefined) { void recover(); recoveryTimer = window.setInterval(recover, RECOVERY_MS); } };
    const retry = () => {
      if (expired) return;
      const delay = Math.min(8_000, 500 * 2 ** attempts++) + Math.floor(Math.random() * 250);
      reconnectTimer = window.setTimeout(() => void connect(), delay);
    };
    const connect = async () => {
      try {
        const { ticket } = await api.socketTicket(session);
        if (disposed || expired) return;
        const protocol = location.protocol === "https:" ? "wss:" : "ws:";
        socket = new WebSocket(`${protocol}//${location.host}/api/rooms/${session.roomCode}/socket`, [`roundword.v1.${ticket}`]);
        socket.onopen = () => { attempts = 0; stopRecovery(); };
        socket.onmessage = (event) => {
          try { const frame = JSON.parse(String(event.data)) as SocketFrame; if (frame.type === "room_snapshot" && frame.v === 1) onRoom(frame.room); } catch { /* Ignore malformed frames. */ }
        };
        socket.onclose = (event) => {
          if (disposed || expired) return;
          if (event.code === 4001) { expire(); return; }
          startRecovery();
          if (event.code === 1008 || event.code === 1011) { onError("실시간 연결 권한이 만료됐어요."); return; }
          retry();
        };
        socket.onerror = () => socket?.close();
      } catch (cause) {
        if (disposed || expired) return;
        if (cause instanceof ApiError && cause.code === "ROOM_NOT_FOUND") { expire(); return; }
        startRecovery();
        if (cause instanceof ApiError && (cause.status === 401 || cause.status === 403)) { onError("실시간 연결 권한이 만료됐어요."); return; }
        onError(cause instanceof Error ? cause.message : "실시간 연결을 시작하지 못했어요.");
        retry();
      }
    };
    void connect();
    return () => { disposed = true; if (reconnectTimer !== undefined) window.clearTimeout(reconnectTimer); stopRecovery(); socket?.close(); };
  }, [session?.roomCode, session?.token, onRoom, onError, onExpired]);
}

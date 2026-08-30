import type { RoomView, Session, SocketTicket } from "./types";

interface SessionResponse { room: RoomView; session: Session }

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly code?: string) { super(message); }
}

async function request<T>(path: string, init: RequestInit = {}, token?: string): Promise<T> {
  const response = await fetch(path, {
    ...init,
    headers: {
      ...(init.body ? { "content-type": "application/json" } : {}),
      ...(token ? { authorization: `Bearer ${token}` } : {}),
      ...init.headers,
    },
  });
  const data = await response.json() as T & { error?: string; code?: string };
  if (!response.ok) throw new ApiError(data.error ?? "요청을 처리하지 못했어요.", response.status, data.code);
  return data;
}

export const api = {
  create: (body: object) => request<SessionResponse>("/api/rooms", { method: "POST", body: JSON.stringify(body) }),
  join: (code: string, name: string) => request<SessionResponse>(`/api/rooms/${code}/join`, { method: "POST", body: JSON.stringify({ name }) }),
  view: (session: Session) => request<RoomView>(`/api/rooms/${session.roomCode}`, {}, session.token),
  socketTicket: (session: Session) => request<SocketTicket>(`/api/rooms/${session.roomCode}/socket-ticket`, { method: "POST" }, session.token),
  word: (session: Session, word: string) => request<RoomView>(`/api/rooms/${session.roomCode}/word`, { method: "POST", body: JSON.stringify({ word }) }, session.token),
  start: (session: Session) => request<RoomView>(`/api/rooms/${session.roomCode}/start`, { method: "POST" }, session.token),
  nextRound: (session: Session) => request<RoomView>(`/api/rooms/${session.roomCode}/next-round`, { method: "POST" }, session.token),
  playerLimit: (session: Session, playerLimit: number) => request<RoomView>(
    `/api/rooms/${session.roomCode}/player-limit`,
    { method: "PATCH", body: JSON.stringify({ playerLimit }) },
    session.token,
  ),
  guess: (session: Session, word: string, elapsedMs: number) =>
    request<RoomView>(
      `/api/rooms/${session.roomCode}/guess`,
      { method: "POST", body: JSON.stringify({ word, elapsedMs }) },
      session.token,
    ),
};

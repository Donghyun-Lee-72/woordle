export type Language = "ko" | "en";
export type RoomPhase = "lobby" | "playing" | "finished";
export type TileState = "correct" | "present" | "absent";

export interface RoomConfig {
  language: Language;
  playerLimit: number;
  tokenLength: number;
  attempts: number;
}

export interface PlayerView {
  seatId: string;
  name: string;
  isHost: boolean;
  isReady: boolean;
  isFinished: boolean;
  isSolved: boolean;
  outcome: "playing" | "solved" | "exhausted";
  finishElapsedMs: number | null;
  rank: number | null;
}

export interface GuessView {
  word: string;
  tokens: string[];
  states: TileState[];
}

export interface RoundResult {
  seatId: string;
  name: string;
  answerOwnerName: string;
  answer: string;
  guesses: GuessView[];
  outcome: "solved" | "exhausted";
  finishElapsedMs: number | null;
  rank: number | null;
}

export interface RoomView {
  code: string;
  phase: RoomPhase;
  config: RoomConfig;
  roundId?: string;
  selfLastElapsedMs: number | null;
  players: PlayerView[];
  selfSeatId: string;
  guesses: GuessView[];
  answerLength: number;
  winnerCount: number;
  results?: RoundResult[];
}

export interface Session {
  roomCode: string;
  partySeatId: string;
  token: string;
}

export interface SocketTicket { ticket: string; expiresInMs: number }
export type ConnectionState = "connecting" | "open" | "closed" | "error";
export interface SocketFrame { type: "room_snapshot"; v: 1; room: RoomView }

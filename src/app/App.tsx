import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, Copy, Minus, Plus, QuestionMark, UsersThree } from "@phosphor-icons/react";
import type { Language, RoomView, RoundResult, Session, TileState } from "./types";
import { api, ApiError } from "./api";
import { HelpDialog } from "./components/HelpDialog";
import { clampFiniteNumber, formatElapsed, MAX_GUESS_ELAPSED_MS } from "./timing";
import { useRoomSocket } from "./useRoomSocket";
import { inspectWord } from "./wordInput";

type HomeMode = "home" | "create" | "join" | "history";
const SESSION_KEY = "roundword-session";
const ROUND_STORAGE_PREFIX = "roundword-round-start";
const HISTORY_KEY = "roundword-history-v1";
const START_REVEAL_MS = 1_200;

function readSession(): Session | undefined {
  try { return JSON.parse(localStorage.getItem(SESSION_KEY) ?? "") as Session; } catch { return undefined; }
}

interface RoundState {
  id: string;
  roomCode: string;
  seatId: string;
  inputEnabledAtEpochMs: number;
  startedPerfMs: number;
}

interface SavedRound {
  roundId: string;
  roomCode: string;
  playedAt: string;
  language: Language;
  tokenLength: number;
  results: Array<Omit<RoundResult, "seatId">>;
}

function readHistory(): SavedRound[] {
  try {
    const value = JSON.parse(localStorage.getItem(HISTORY_KEY) ?? "[]") as unknown;
    return Array.isArray(value) ? value as SavedRound[] : [];
  } catch { return []; }
}

function saveFinishedRound(room: RoomView): SavedRound[] {
  const history = readHistory();
  if (room.phase !== "finished" || !room.roundId || !room.results || history.some((item) => item.roundId === room.roundId)) return history;
  const next = [{
    roundId: room.roundId,
    roomCode: room.code,
    playedAt: new Date().toISOString(),
    language: room.config.language,
    tokenLength: room.config.tokenLength,
    results: room.results.map(({ seatId: _seatId, ...result }) => result),
  }, ...history].slice(0, 20);
  try { localStorage.setItem(HISTORY_KEY, JSON.stringify(next)); } catch { /* Ignore storage failures. */ }
  return next;
}

function roundStorageKey(code: string, seatId: string, roundId: string): string {
  return `${ROUND_STORAGE_PREFIX}:${code}:${seatId}:${roundId}`;
}

function readRoundStart(key: string): number | null {
  try {
    return clampFiniteNumber(sessionStorage.getItem(key));
  } catch {
    return null;
  }
}

function Stepper({ label, value, min, max, onChange, suffix }: { label: string; value: number; min: number; max: number; onChange: (next: number) => void; suffix: string }) {
  return (
    <div className="stepper-row">
      <div><strong>{label}</strong><span>{min}에서 {max}{suffix}</span></div>
      <div className="stepper" role="group" aria-label={label}>
        <button type="button" aria-label={`${label} 줄이기`} disabled={value <= min} onClick={() => onChange(value - 1)}><Minus size={18} weight="bold" /></button>
        <output aria-live="polite">{value}{suffix}</output>
        <button type="button" aria-label={`${label} 늘리기`} disabled={value >= max} onClick={() => onChange(value + 1)}><Plus size={18} weight="bold" /></button>
      </div>
    </div>
  );
}

function Board({ room }: { room: RoomView }) {
  const emptyRows = Math.max(0, room.config.attempts - room.guesses.length);
  return (
    <div className="board" aria-label="게임 판">
      {room.guesses.map((guess, row) => (
        <div className="tile-row" key={`${guess.word}-${row}`}>
          {guess.tokens.map((token, index) => <span className={`tile ${guess.states[index]}`} key={`${token}-${index}`}>{token.toUpperCase()}</span>)}
        </div>
      ))}
      {Array.from({ length: emptyRows }, (_, row) => (
        <div className="tile-row" key={`empty-${row}`}>
          {Array.from({ length: room.answerLength }, (_, index) => <span className="tile empty" key={index} />)}
        </div>
      ))}
    </div>
  );
}

function StandingRow({ rank, outcome, elapsedMs, name }: { rank: number | null; outcome: "playing" | "solved" | "exhausted"; elapsedMs: number | null; name: string }) {
  const label = outcome === "solved" ? elapsedMs === null ? "기록 없음" : `기록 ${formatElapsed(elapsedMs)}` : outcome === "exhausted" ? "DNF" : "진행 중";
  return (
    <li className="standing-row">
      <span className="standing-rank">{rank === null ? "—" : `#${rank}`}</span>
      <span className="standing-name">{name}</span>
      <span className="standing-meta">{label}</span>
    </li>
  );
}

const KOREAN_KEYS = [[..."ㄱㄴㄷㄹㅁㅂㅅ"], [..."ㅇㅈㅊㅋㅌㅍㅎ"], [..."ㅏㅑㅓㅕㅗㅛㅜㅠㅡㅣ"]];
const ENGLISH_KEYS = [[..."QWERTYUIOP"], [..."ASDFGHJKL"], [..."ZXCVBNM"]];
const STATE_PRIORITY: Record<TileState, number> = { absent: 1, present: 2, correct: 3 };

function UsedKeyboard({ room }: { room: RoomView }) {
  const states = new Map<string, TileState>();
  for (const guess of room.guesses) guess.tokens.forEach((token, index) => {
    const key = token.toUpperCase();
    const state = guess.states[index];
    if (!states.has(key) || STATE_PRIORITY[state] > STATE_PRIORITY[states.get(key)!]) states.set(key, state);
  });
  const rows = room.config.language === "ko" ? KOREAN_KEYS : ENGLISH_KEYS;
  return <div className="used-keyboard" aria-label="사용한 글자 상태">{rows.map((row, index) => <div className="key-row" key={index}>{row.map((key) => <span className={`key ${states.get(key) ?? "unused"}`} key={key}>{key}</span>)}</div>)}</div>;
}

function ResultDetails({ results }: { results: RoundResult[] }) {
  return <section className="round-results"><h2>이번 판 기록</h2>{[...results].sort((a, b) => (a.rank ?? 999) - (b.rank ?? 999)).map((result) => <article className="result-card" key={result.seatId}>
    <div><strong>{result.name}</strong><span>{result.outcome === "solved" ? `#${result.rank} · ${result.finishElapsedMs == null ? "기록 없음" : formatElapsed(result.finishElapsedMs)}` : "DNF"}</span></div>
    <p><b>{result.answerOwnerName}</b>이 낸 단어 <strong>{result.answer}</strong></p>
    <p className="result-guesses">{result.guesses.length ? result.guesses.map((guess) => guess.word).join(" → ") : "추측 기록 없음"}</p>
  </article>)}</section>;
}

export function App() {
  const [mode, setMode] = useState<HomeMode>("home");
  const [name, setName] = useState("");
  const [code, setCode] = useState("");
  const [language, setLanguage] = useState<Language>("ko");
  const [playerLimit, setPlayerLimit] = useState(2);
  const [tokenLength, setTokenLength] = useState(5);
  const [session, setSession] = useState<Session | undefined>(readSession);
  const [room, setRoom] = useState<RoomView>();
  const [word, setWord] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [expired, setExpired] = useState(false);
  const [roundState, setRoundState] = useState<RoundState | null>(null);
  const [activeElapsedMs, setActiveElapsedMs] = useState(0);
  const [showStartOverlay, setShowStartOverlay] = useState(false);
  const [history, setHistory] = useState<SavedRound[]>(readHistory);
  const revealTimerRef = useRef<number | undefined>(undefined);
  const previousRoomRef = useRef<RoomView | undefined>(undefined);
  const roundStateRef = useRef<RoundState | null>(null);

  const self = useMemo(() => room?.players.find((player) => player.seatId === room.selfSeatId), [room]);
  const standings = useMemo(() => {
    if (!room) return [];
    return [...room.players].sort((left, right) => {
      if (left.rank === null && right.rank === null) return left.name.localeCompare(right.name);
      if (left.rank === null) return 1;
      if (right.rank === null) return -1;
      if (left.rank !== right.rank) return left.rank - right.rank;
      if (left.finishElapsedMs == null && right.finishElapsedMs == null) return left.name.localeCompare(right.name);
      if (left.finishElapsedMs == null) return 1;
      if (right.finishElapsedMs == null) return -1;
      return left.finishElapsedMs - right.finishElapsedMs;
    });
  }, [room]);
  const displayElapsedMs = self?.isFinished && self.finishElapsedMs !== null ? self.finishElapsedMs : activeElapsedMs;
  const nowCanType = room?.phase === "playing" && self && !self.isFinished && roundState !== null && Date.now() >= roundState.inputEnabledAtEpochMs;
  const showStandings = room?.phase === "finished" || room?.players.some((player) => player.outcome !== "playing");
  const inputInspection = useMemo(() => room ? inspectWord(word, room.config.language, room.config.tokenLength) : { valid: false, message: "" }, [room, word]);
  const allReady = room?.players.length !== 0 && room?.players.every((player) => player.isReady);

  const clearRevealTimer = useCallback(() => {
    if (revealTimerRef.current !== undefined) {
      window.clearTimeout(revealTimerRef.current);
      revealTimerRef.current = undefined;
    }
  }, []);

  const updateRoundState = useCallback((next: RoundState | null) => {
    roundStateRef.current = next;
    setRoundState(next);
  }, []);

  const computeRoundState = useCallback((next: RoomView) => {
    const previous = previousRoomRef.current;
    if (previous?.roundId && previous.roundId !== next.roundId && previous.phase === "playing") {
      try {
        const previousKey = roundStorageKey(previous.code, previous.selfSeatId, previous.roundId);
        sessionStorage.removeItem(previousKey);
      } catch { /* Ignore local storage failures. */ }
    }

    if (next.phase === "playing" && next.roundId && next.selfSeatId) {
      const active = roundStateRef.current;
      if (
        active?.id === next.roundId &&
        active.roomCode === next.code &&
        active.seatId === next.selfSeatId
      ) {
        return;
      }
      const key = roundStorageKey(next.code, next.selfSeatId, next.roundId);
      const now = Date.now();
      const storedStart = readRoundStart(key);
      const resumedElapsedMs = Math.max(0, next.selfLastElapsedMs ?? 0);
      const timerOriginEpochMs = storedStart ?? now + START_REVEAL_MS - resumedElapsedMs;
      const inputEnabledAtEpochMs = storedStart === null ? now + START_REVEAL_MS : now;
      const startedPerfMs = performance.now() + (timerOriginEpochMs - now);
      if (storedStart === null) {
        try {
          sessionStorage.setItem(key, String(timerOriginEpochMs));
        } catch { /* Ignore session storage failures. */ }
        clearRevealTimer();
        setShowStartOverlay(true);
        revealTimerRef.current = window.setTimeout(() => setShowStartOverlay(false), Math.max(1, START_REVEAL_MS));
      } else {
        clearRevealTimer();
        setShowStartOverlay(false);
      }
      updateRoundState({
        id: next.roundId,
        roomCode: next.code,
        seatId: next.selfSeatId,
        inputEnabledAtEpochMs,
        startedPerfMs,
      });
      return;
    }

    if (next.phase !== "playing" || next.roundId == null) {
      clearRevealTimer();
      setShowStartOverlay(false);
      updateRoundState(null);
    }
  }, [clearRevealTimer, updateRoundState]);

  const applyRoom = useCallback((next: RoomView) => {
    computeRoundState(next);
    previousRoomRef.current = next;
    if (next.phase === "finished") setHistory(saveFinishedRound(next));
    setRoom(next);
  }, [computeRoundState]);
  const showSocketError = useCallback((message: string) => setError(message), []);
  const expireLocal = useCallback(() => {
    localStorage.removeItem(SESSION_KEY); setSession(undefined); setRoom(undefined); setWord(""); setError(""); setExpired(true);
    updateRoundState(null);
    setShowStartOverlay(false);
    setActiveElapsedMs(0);
    clearRevealTimer();
  }, [clearRevealTimer, updateRoundState]);
  useRoomSocket(session, applyRoom, showSocketError, expireLocal);

  const storeSession = (next: Session) => {
    setExpired(false); localStorage.setItem(SESSION_KEY, JSON.stringify(next));
    setSession(next);
  };

  const perform = async (action: () => Promise<void>) => {
    setBusy(true); setError("");
    try { await action(); } catch (cause) {
      if (cause instanceof ApiError && cause.code === "ROOM_NOT_FOUND") expireLocal();
      else setError(cause instanceof Error ? cause.message : "요청을 처리하지 못했어요.");
    }
    finally { setBusy(false); }
  };

  const createRoom = () => perform(async () => {
    const result = await api.create({ name, language, playerLimit, tokenLength });
    setRoom(result.room); storeSession(result.session);
  });

  const joinRoom = () => perform(async () => {
    const result = await api.join(code, name);
    setRoom(result.room); storeSession(result.session);
  });

  const submitWord = () => session && perform(async () => { applyRoom(await api.word(session, word)); setWord(""); });
  const startRound = () => session && perform(async () => applyRoom(await api.start(session)));
  const nextRound = () => session && perform(async () => { applyRoom(await api.nextRound(session)); setWord(""); });
  const changePlayerLimit = (next: number) => session && perform(async () => applyRoom(await api.playerLimit(session, next)));
  const elapsedForNextGuess = () => {
    if (!roundState) return 0;
    return Math.min(MAX_GUESS_ELAPSED_MS, Math.max(0, Math.floor(performance.now() - roundState.startedPerfMs)));
  };
  const submitGuess = () => session && perform(async () => {
    const elapsedMs = elapsedForNextGuess();
    applyRoom(await api.guess(session, word, elapsedMs));
    setWord("");
  });

  const leaveLocal = () => {
    localStorage.removeItem(SESSION_KEY); setSession(undefined); setRoom(undefined); setMode("home"); setError(""); setWord(""); setExpired(false);
    updateRoundState(null); setShowStartOverlay(false); clearRevealTimer();
  };

  useEffect(() => {
    if (!roundState || room?.phase !== "playing" || self?.isFinished) {
      setActiveElapsedMs(0);
      return;
    }
    let frame = requestAnimationFrame(function tick() {
      setActiveElapsedMs(Math.max(0, performance.now() - roundState.startedPerfMs));
      frame = requestAnimationFrame(tick);
    });
    return () => window.cancelAnimationFrame(frame);
  }, [roundState, room?.phase, self?.isFinished]);

  useEffect(() => {
    return () => clearRevealTimer();
  }, [clearRevealTimer]);

  return (
    <main className="app-shell">
      <header className="topbar">
        <button className="wordmark" type="button" onClick={leaveLocal} aria-label="RoundWord 홈">RoundWord<span>.</span></button>
        <div className="help-anchor">
          <span className="help-tooltip">게임 방법</span>
          <button className="help-button" type="button" aria-label="게임 방법 열기" onClick={() => setHelpOpen(true)}><QuestionMark size={18} weight="bold" /></button>
        </div>
      </header>

      {expired && <section className="status-panel" aria-live="polite"><h1>방이 만료됐어요</h1><p>오래 활동이 없어 방과 게임 기록을 삭제했어요.</p><button className="primary" type="button" onClick={leaveLocal}>홈으로 가기</button></section>}

      {!session && !expired && (
        <section className="home-panel">
          <div className="intro">
            <span className="symbol-stack" aria-hidden="true"><i>W</i><i>ㄱ</i><i>?</i></span>
            <h1>내 단어는 숨기고,<br />친구의 단어를 맞혀요.</h1>
            <p>2명부터 9명까지. 한글 자모와 영어 글자로 함께 즐기는 실시간 워들.</p>
          </div>

          {mode === "home" && <div className="actions"><button className="primary" onClick={() => setMode("create")}>방 만들기</button><button className="secondary" onClick={() => setMode("join")}>코드로 참여하기</button>{history.length > 0 && <button className="text-button" onClick={() => setMode("history")}>이 기기의 지난 기록 {history.length}개</button>}</div>}

          {mode === "history" && <section className="history-panel"><button type="button" className="back-link" onClick={() => setMode("home")}>← 처음으로</button><h2>지난 기록</h2><p className="muted">이 브라우저에 최근 20판까지 저장돼요.</p>{history.map((item) => <article className="history-round" key={item.roundId}><div><strong>{new Date(item.playedAt).toLocaleString()}</strong><span>방 {item.roomCode} · {item.language === "ko" ? `자모 ${item.tokenLength}개` : `${item.tokenLength} letters`}</span></div>{item.results.map((result, index) => <p key={`${result.name}-${index}`}>{result.rank == null ? "—" : `#${result.rank}`} {result.name} · {result.answer} · {result.outcome === "solved" && result.finishElapsedMs != null ? formatElapsed(result.finishElapsedMs) : "DNF"}</p>)}</article>)}</section>}

          {(mode === "create" || mode === "join") && (
            <form className="form-panel" onSubmit={(event) => { event.preventDefault(); void (mode === "create" ? createRoom() : joinRoom()); }}>
              <button type="button" className="back-link" onClick={() => setMode("home")}>← 처음으로</button>
              <h2>{mode === "create" ? "새 방 만들기" : "방에 참여하기"}</h2>
              <label><span>이름</span><input value={name} maxLength={12} autoComplete="nickname" placeholder="게임에서 쓸 이름" onChange={(event) => setName(event.target.value)} /></label>
              {mode === "join" && <label><span>방 코드</span><input className="code-input" value={code} inputMode="numeric" pattern="[0-9]{4}" maxLength={4} placeholder="0000" onChange={(event) => setCode(event.target.value.replace(/\D/g, ""))} /></label>}
              {mode === "create" && <>
                <fieldset><legend>언어</legend><div className="segmented"><button type="button" aria-pressed={language === "ko"} onClick={() => setLanguage("ko")}>한글</button><button type="button" aria-pressed={language === "en"} onClick={() => setLanguage("en")}>English</button></div></fieldset>
                <Stepper label="참가 인원" value={playerLimit} min={2} max={9} suffix="명" onChange={setPlayerLimit} />
                <Stepper label={language === "ko" ? "자모 수" : "글자 수"} value={tokenLength} min={4} max={7} suffix="개" onChange={setTokenLength} />
              </>}
              {error && <p className="error" role="alert">{error}</p>}
              <button className="primary" disabled={busy || !name.trim() || (mode === "join" && code.length !== 4)}>{busy ? "연결 중..." : mode === "create" ? "방 만들기" : "참여하기"}</button>
            </form>
          )}
        </section>
      )}

      {session && !room && <section className="status-panel" aria-live="polite"><div className="spinner" /><h1>방을 불러오는 중</h1><p>잠시만 기다려 주세요.</p>{error && <p className="error">{error}</p>}</section>}

      {session && room?.phase === "lobby" && (
        <section className="room-panel">
          <div className="room-heading"><p className="kicker">대기실</p><h1>친구를 초대하세요</h1><button className="room-code" type="button" onClick={async () => { await navigator.clipboard.writeText(room.code); setCopied(true); window.setTimeout(() => setCopied(false), 1400); }}><span>{room.code}</span>{copied ? <Check size={20} weight="bold" /> : <Copy size={20} />}</button><p>{copied ? "복사했어요" : "코드를 눌러 복사"}</p></div>
          <div className="lobby-grid">
            <div className="participants"><div className="section-title"><h2>참가자</h2><span><UsersThree size={18} /> {room.players.length}/{room.config.playerLimit}</span></div>{room.players.map((player) => <div className="player-row" key={player.seatId}><span className="avatar">{player.name.slice(0, 1).toUpperCase()}</span><strong>{player.name}{player.isHost && <small>방장</small>}</strong><span className={player.isReady ? "ready" : "waiting"}>{player.isReady ? "준비됨" : "입장"}</span></div>)}{self?.isHost && <div className="lobby-controls"><Stepper label="참가 정원" value={room.config.playerLimit} min={Math.max(2, room.players.length)} max={9} suffix="명" onChange={(next) => { void changePlayerLimit(next); }} /><button className="primary" type="button" disabled={busy || room.players.length < 2 || !allReady} onClick={() => { void startRound(); }}>{busy ? "처리 중..." : "게임 시작"}</button><p className="muted">정원이 차지 않아도 현재 참가자 전원이 준비하면 시작할 수 있어요.</p></div>}</div>
            <form className="word-entry" onSubmit={(event) => { event.preventDefault(); void submitWord(); }}><div><p className="kicker">나만 보여요</p><h2>{self?.isReady ? "단어를 바꿀까요?" : "내 단어를 정하세요"}</h2><p>{room.config.language === "ko" ? `${room.config.tokenLength}개 기본 자모인 사전 단어` : `${room.config.tokenLength}글자인 영어 사전 단어`}</p></div><label><span>비밀 단어</span><input value={word} autoCapitalize="none" autoComplete="off" placeholder={room.config.language === "ko" ? "예: 사과" : "e.g. apple"} onChange={(event) => setWord(event.target.value)} /></label>{inputInspection.message && <p className={inputInspection.valid ? "input-ok" : "input-hint"}>{inputInspection.message}</p>}{error && <p className="error" role="alert">{error}</p>}<button className="primary" disabled={busy || !inputInspection.valid}>{busy ? "사전 확인 중..." : self?.isReady ? "단어 바꾸기" : "이 단어로 준비"}</button><p className="muted">입력 형식과 길이는 이 기기에서 바로 확인하고, 사전 등재 여부만 서버에서 확인해요.</p></form>
          </div>
        </section>
      )}

      {session && room && (room.phase === "playing" || room.phase === "finished") && (
        <section className="game-panel">
          {showStartOverlay && <div className="start-overlay" role="status" aria-live="polite"><span>준비 완료</span><strong>시작!</strong></div>}
          <div className="game-meta"><span>방 {room.code}</span><strong>{room.config.language === "ko" ? `자모 ${room.config.tokenLength}개` : `${room.config.tokenLength} letters`}</strong><span>{room.guesses.length}/{room.config.attempts}</span></div>
          <div className="game-copy">
            <p className="kicker">{room.phase === "finished" ? "게임 종료" : self?.isFinished ? "제출 완료" : "배정 완료"}</p>
            <h1>{room.phase === "finished" ? `${room.winnerCount}명이 맞혔어요` : self?.isFinished ? "다른 친구를 기다려요" : "친구의 단어를 맞혀보세요"}</h1>
            {self?.isFinished ? (
              <p className="elapsed">내 기록 {self.outcome === "solved" ? self.finishElapsedMs === null ? "기록 없음" : formatElapsed(self.finishElapsedMs) : "DNF"}</p>
            ) : (
              <p className="elapsed">경과시간 {formatElapsed(displayElapsedMs)}</p>
            )}
          </div>
          <Board room={room} />
          {room.phase === "playing" && <UsedKeyboard room={room} />}
          {!self?.isFinished && room.phase === "playing" && <form className="guess-form" onSubmit={(event) => { event.preventDefault(); void submitGuess(); }}><label><span>추측 단어</span><input value={word} disabled={!nowCanType} autoFocus autoComplete="off" autoCapitalize="none" placeholder={room.config.language === "ko" ? "사전에 있는 단어" : "dictionary word"} onChange={(event) => setWord(event.target.value)} /></label>{inputInspection.message && <p className={inputInspection.valid ? "input-ok" : "input-hint"}>{inputInspection.message}</p>}{error && <p className="error" role="alert">{error}</p>}<button className="primary" disabled={busy || !inputInspection.valid || !nowCanType}>{busy ? "사전 확인 중..." : "확인"}</button></form>}
          {(self?.isFinished || room.phase === "finished") && <div className="finish-actions"><p>{room.phase === "finished" ? "결과를 이 브라우저의 지난 기록에 저장했어요." : "확정된 기록은 순위표에 바로 반영돼요."}</p>{room.phase === "finished" && self?.isHost && <button className="primary" type="button" disabled={busy} onClick={() => { void nextRound(); }}>같은 멤버로 다음 판</button>}<button className="secondary" type="button" onClick={leaveLocal}>홈으로 나가기</button></div>}
          {showStandings && (
            <section className="standings" aria-live="polite">
              <h2>순위</h2>
              <ul>
                {standings.map((player) => <StandingRow key={player.seatId} rank={player.rank} outcome={player.outcome} elapsedMs={player.finishElapsedMs} name={player.name} />)}
              </ul>
            </section>
          )}
          {room.phase === "finished" && room.results && <ResultDetails results={room.results} />}
        </section>
      )}
      <HelpDialog open={helpOpen} onClose={() => setHelpOpen(false)} />
      <footer className="dictionary-credit">한국어 사전 자료: <a href="https://stdict.korean.go.kr" target="_blank" rel="noreferrer">국립국어원 표준국어대사전</a> · <a href="https://creativecommons.org/licenses/by-sa/2.0/kr/" target="_blank" rel="noreferrer">CC BY-SA 2.0 KR</a></footer>
    </main>
  );
}

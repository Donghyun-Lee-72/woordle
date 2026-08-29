export const MAX_GUESS_ELAPSED_MS = 21_600_000;

export function formatElapsed(milliseconds: number): string {
  const safeMs = Math.max(0, Math.floor(milliseconds));
  const totalMinutes = Math.floor(safeMs / 60000);
  const seconds = Math.floor((safeMs % 60000) / 1000);
  const tenth = Math.floor((safeMs % 1000) / 100);
  return `${totalMinutes}:${String(seconds).padStart(2, "0")}.${tenth}`;
}

export function clampFiniteNumber(value: string | null): number | null {
  if (value === null) return null;
  if (!/^(0|[1-9]\d*)$/.test(value)) return null;
  const parsed = Number(value);
  return Number.isSafeInteger(parsed) ? parsed : null;
}

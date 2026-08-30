import type { Language } from "./types";

const initials = [..."ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"];
const medials = [..."ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"];
const finals = ["", ..."ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"];
const expansions: Record<string, string[]> = {
  "ㄲ": ["ㄱ", "ㄱ"], "ㄸ": ["ㄷ", "ㄷ"], "ㅃ": ["ㅂ", "ㅂ"], "ㅆ": ["ㅅ", "ㅅ"], "ㅉ": ["ㅈ", "ㅈ"],
  "ㅐ": ["ㅏ", "ㅣ"], "ㅔ": ["ㅓ", "ㅣ"], "ㅒ": ["ㅑ", "ㅣ"], "ㅖ": ["ㅕ", "ㅣ"], "ㅘ": ["ㅗ", "ㅏ"],
  "ㅙ": ["ㅗ", "ㅏ", "ㅣ"], "ㅚ": ["ㅗ", "ㅣ"], "ㅝ": ["ㅜ", "ㅓ"], "ㅞ": ["ㅜ", "ㅓ", "ㅣ"],
  "ㅟ": ["ㅜ", "ㅣ"], "ㅢ": ["ㅡ", "ㅣ"], "ㄳ": ["ㄱ", "ㅅ"], "ㄵ": ["ㄴ", "ㅈ"],
  "ㄶ": ["ㄴ", "ㅎ"], "ㄺ": ["ㄹ", "ㄱ"], "ㄻ": ["ㄹ", "ㅁ"], "ㄼ": ["ㄹ", "ㅂ"],
  "ㄽ": ["ㄹ", "ㅅ"], "ㄾ": ["ㄹ", "ㅌ"], "ㄿ": ["ㄹ", "ㅍ"], "ㅀ": ["ㄹ", "ㅎ"], "ㅄ": ["ㅂ", "ㅅ"],
};

function expand(token: string): string[] {
  return expansions[token] ?? [token];
}

export function tokenizeKoreanInput(value: string): string[] {
  const tokens: string[] = [];
  for (const character of value.normalize("NFC").trim().replace(/\s+/g, "")) {
    const codepoint = character.codePointAt(0) ?? 0;
    if (codepoint < 0xac00 || codepoint > 0xd7a3) throw new Error("완성형 한글만 입력할 수 있어요.");
    const offset = codepoint - 0xac00;
    tokens.push(...expand(initials[Math.floor(offset / 588)]));
    tokens.push(...expand(medials[Math.floor((offset % 588) / 28)]));
    const final = offset % 28;
    if (final) tokens.push(...expand(finals[final]));
  }
  return tokens;
}

export function inspectWord(value: string, language: Language, expectedLength: number): { valid: boolean; message: string } {
  if (!value.trim()) return { valid: false, message: "" };
  try {
    const tokens = language === "ko"
      ? tokenizeKoreanInput(value)
      : [...value.normalize("NFKC").trim().toLowerCase()];
    if (language === "en" && !/^[a-z]+$/.test(tokens.join(""))) {
      return { valid: false, message: "영문 알파벳만 입력할 수 있어요." };
    }
    const unit = language === "ko" ? "자모" : "글자";
    return tokens.length === expectedLength
      ? { valid: true, message: `${tokens.length}/${expectedLength} ${unit} · 입력 형식 확인됨` }
      : { valid: false, message: `${tokens.length}/${expectedLength} ${unit}` };
  } catch (error) {
    return { valid: false, message: error instanceof Error ? error.message : "입력 형식이 맞지 않아요." };
  }
}

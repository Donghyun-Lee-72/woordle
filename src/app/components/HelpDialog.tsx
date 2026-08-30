import { useEffect, useRef } from "react";
import { X } from "@phosphor-icons/react";

interface Props { open: boolean; onClose: () => void }

export function HelpDialog({ open, onClose }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog ref={dialogRef} className="help-dialog" onClose={onClose} onClick={(event) => {
      if (event.target === dialogRef.current) onClose();
    }}>
      <div className="help-sheet">
        <div className="help-title-row">
          <div>
            <p className="kicker">게임 방법</p>
            <h2>친구가 고른 단어를 맞혀요</h2>
          </div>
          <button className="icon-button" type="button" aria-label="도움말 닫기" onClick={onClose}><X size={20} weight="bold" /></button>
        </div>
        <ol className="rule-list">
          <li>모든 참가자가 사전에 있는 단어 하나를 내고, 준비가 끝나면 방장이 시작합니다.</li>
          <li>서버가 자기 단어를 제외하고 무작위로 하나씩 배정합니다.</li>
          <li>초록은 자리까지 정답, 노랑은 다른 자리에 있는 글자, 회색은 없는 글자입니다.</li>
          <li>시작 효과가 끝나 입력이 열리는 순간부터 각 브라우저의 로컬 타이머가 흐릅니다.</li>
          <li>맞힌 시간으로 순위를 매기며 같은 기록은 공동 순위, 끝내 맞히지 못하면 DNF입니다. 확정된 기록은 진행 중에도 보여요.</li>
        </ol>
        <div className="tile-example" aria-label="APPLE 채점 예시">
          {["A", "P", "P", "L", "E"].map((letter, index) => <span key={index} className={`tile ${index < 2 ? "correct" : index === 2 ? "present" : "absent"}`}>{letter}</span>)}
        </div>
        <div className="rule-note">
          <strong>한글은 기본 자모 수로 셉니다.</strong>
          <span>까치 = ㄱ ㄱ ㅏ ㅊ ㅣ</span>
          <span>사과 = ㅅ ㅏ ㄱ ㅗ ㅏ</span>
          <span>값 = ㄱ ㅏ ㅂ ㅅ</span>
          <span>새 = ㅅ ㅏ ㅣ · 게 = ㄱ ㅓ ㅣ · 외 = ㅇ ㅗ ㅣ</span>
          <span>ㅐ·ㅔ·ㅚ 같은 합성 모음은 기본 자모 2개 이상으로 펼칩니다.</span>
        </div>
        <p className="muted">같은 글자가 여러 번 나오면 정답에 있는 개수까지만 색이 붙습니다. 사전에 없거나 형식이 맞지 않는 입력은 시도 횟수를 쓰지 않아요. 게임이 끝나면 전체 결과를 공개하고 이 브라우저의 지난 기록에 저장합니다.</p>
      </div>
    </dialog>
  );
}

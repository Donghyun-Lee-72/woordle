# RoundWord

RoundWord는 친구들이 각자 낸 단어를 서로 무작위로 배정받아 푸는 2명부터 9명용 멀티플레이 Wordle입니다. 한글 모드는 음절 수가 아니라 24개 기본 자모 토큰 수로 판을 만듭니다.

> 현재 상태: 로컬 수직 MVP. 게임 생성, 참여, 방장 시작, 단어 제출, 배정, 추측, 결과 공개, 같은 파티의 다음 판, Hibernation WebSocket snapshot 전송이 동작합니다.
> 타이머는 클라이언트 기준으로만 동작하고 라운드별 순위/DNF는 공개된 로컬 측정값으로 산정합니다.

## 무엇이 다른가요?

- 4자리 코드로 2명부터 9명이 같은 방에 참여합니다.
- 각 플레이어는 사전에 있는 비밀 단어 하나를 제출합니다.
- 서버는 누구도 자기 단어를 받지 않도록 균등한 무작위 배정을 만듭니다.
- 현재 참가자가 모두 준비하면 정원이 차지 않아도 방장이 시작할 수 있고, 이때 `roundId`를 생성합니다.
- 타이머는 클라이언트에서 `performance.now()` 기준으로 계산하고, 같은 탭의 재접속은 저장된 시작 시각을 재사용해 연속됩니다.
- 순위는 정답 플레이어의 `finishElapsedMs` 기반 공동 순위로 산정하고, DNF는 순위 미배정입니다.
- 확정된 기록과 중간 순위는 게임 진행 중에도 참가자 화면에 반영됩니다.
- 종료 뒤에는 출제자, 배정된 정답, 참가자별 추측과 최종 기록을 공개하고 같은 멤버로 다음 판을 준비할 수 있습니다.
- 브라우저는 종료 결과를 해당 기기의 `localStorage`에 최근 20판까지 보관합니다.
- 한글은 쌍자음, 이중모음, 겹받침을 24개 기본 자모로 펼칩니다.
- 반복 글자는 정답에 있는 개수까지만 초록색 또는 노란색으로 판정합니다.
- 계정과 영구 참가자 ID를 만들지 않습니다. 임시 `partySeatId`는 현재 파티가 끝나면 폐기됩니다.
- 입력 형식과 토큰 길이는 브라우저에서 즉시 검사하고, 사전 등재 여부만 서버에서 확인합니다.

## 기술 구성

- 게임 규칙과 서버: Python 3.13
- 엣지 런타임: Cloudflare Python Workers
- 방 상태: SQLite-backed Durable Objects
- 운영 실시간 연결: Durable Objects WebSocket Hibernation (좌석별 snapshot push)
- 화면: React 19, TypeScript, Vite
- Python 환경: uv
- 테스트와 정적 검사: pytest, Ruff

Cloudflare Python Workers는 2026년 8월 현재 beta입니다. Durable Objects와 WebSocket Hibernation은 공식 지원되지만, 운영 배포 전 런타임 변경사항을 다시 확인해야 합니다.

## 로컬 실행

필수 도구는 Node.js 24 이상, npm, [uv](https://docs.astral.sh/uv/)입니다.

```bash
cd roundword
npm install
uv sync
npm run dev:edge
```

빌드 후 `pywrangler`가 React 정적 파일, Python Worker, 로컬 Durable Object를 함께 실행합니다. 표시된 주소를 서로 다른 브라우저 창에서 열면 2인 흐름을 시험할 수 있습니다.

프런트엔드만 빠르게 확인하려면 `npm run dev`를 사용합니다. 이 경우 API는 따로 실행되지 않습니다.

운영 서비스는 [roundword.donghyunlee.me](https://roundword.donghyunlee.me)에서 제공합니다.

## 사전 검증

운영 단어와 추측은 Worker가 외부 사전으로 검증한다. `STDICT_API_KEY`가 설정된 운영 환경의 한국어는 국립국어원 표준국어대사전 Open API에서 정확한 표제어만 확인한다. 영어는 공개 Wikimedia Wiktionary Action API에서 정확한 표제어와 `==English==` 구획을 확인한다. 요청에는 단어와 사전 API 매개변수만 들어가며 방 코드, 이름, resume token은 보내지 않는다. 뜻풀이·용례·멀티미디어는 사용하지 않고 응답은 저장하거나 캐시하지 않는다. 키가 없는 로컬 개발 환경은 한국어 Wiktionary와 작은 내장 seed를 사용한다.

한국어 사전 자료의 출처는 국립국어원 표준국어대사전이며 [CC BY-SA 2.0 KR](https://creativecommons.org/licenses/by-sa/2.0/kr/)에 따라 이용한다.

## 검증

```bash
npm run check
```

이 명령은 Ruff lint와 formatting check, pytest 규칙 테스트, TypeScript 검사와 Vite production build를 순서대로 실행합니다. 핵심 테스트는 한글 자모 분해, 반복 토큰 채점, 2명부터 9명의 자기 배정 없는 무작위 순열을 다룹니다.

## 저장소 구조

```text
src/
  entry.py             Cloudflare Python Worker HTTP 진입점
  roundword/           순수 규칙, 사전 어댑터, Durable Object
  app/                 React 브라우저 UI
tests/                 Python 규칙 회귀 테스트
docs/
  architecture.md      네트워크, 실시간성, 상태 경계
  game-rules.md        한글·영어 규칙과 채점
  privacy.md           파티 단위 임시 데이터 정책
  deployment.md        배포, 버전 조회, 롤백 절차
```

## 설계 원칙

- 클라이언트는 게임 진행 중 정답이나 전체 배정표를 받지 않으며, 종료 snapshot에서만 결과를 받습니다.
- 사전 API 호출은 Worker에서 끝내고 Durable Object 안에서는 외부 API를 호출하지 않습니다.
- socket ticket은 URL query가 아니라 WebSocket subprotocol로만 전달합니다.
- 방 상태 전이는 하나의 Durable Object에서 직렬 처리합니다.
- resume token은 해시로 저장하고 로그에는 남기지 않습니다.
- 영구 프로필, 교차 파티 추적, 장기 승수는 제품 범위가 아닙니다.

자세한 내용은 [아키텍처](docs/architecture.md), [게임 규칙](docs/game-rules.md), [개인정보와 데이터 수명](docs/privacy.md), [배포 가이드](docs/deployment.md)를 참고하세요.

## 로드맵

1. 파티 수명 승수
2. 플레이어당 여러 단어를 미리 내는 연속단어 모드
3. 운영 사전 관측성과 장애 안내 개선

## 기여와 라이선스

이 저장소는 초기 개발 단계입니다. 버그 제보에는 재현 단계, 기대 결과, 실제 결과를 포함해 주세요. 규칙 변경 제안은 한글 자모 또는 반복 글자 예시를 함께 제시하면 검토하기 쉽습니다.

아직 오픈소스 라이선스를 선택하지 않았습니다. 저장소가 공개되어 있어도 별도 라이선스가 추가되기 전에는 일반적인 열람·포크 외의 이용 권한이 자동으로 부여되지 않습니다.

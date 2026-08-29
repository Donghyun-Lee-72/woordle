# Development plan

이 계획은 Claude Code Lab 3의 Opus/high가 현재 저장소를 읽고 작성한 초안을 바탕으로 한다. Codex Sol은 사용자 결정과 현재 구현 경계를 대조해 구현 소유권, 친선 시간 순위, Hibernation 실패 정책을 수정했다.

## 도착점

- 개발용 1.5초 폴링을 운영 Hibernation WebSocket으로 교체한다.
- 풀이 시간은 각 클라이언트에서 입력이 활성화되는 순간부터 잰다.
- 클라이언트 시간으로 라운드 순위와 현재 파티 승수를 계산한다.
- 승수와 임시 좌석은 현재 파티 안에서만 유효하다. 영구 신원과 교차 파티 전적은 만들지 않는다.
- 같은 멤버가 방을 유지한 채 단어 하나짜리 라운드를 연속으로 진행한다.
- 이후 플레이어당 여러 단어를 미리 내는 연속단어 큐를 추가한다.

## 역할과 소유권

- 계획: Claude Code Lab 3, Opus/high
- 계획 및 통합 검토: Codex Sol
- 유일한 구현자: Codex Terra
- 기능·회귀 리뷰: Claude Sonnet
- 아키텍처·정합성 리뷰: Claude Opus
- 커밋, 푸시, 배포 판단: Codex Sol이 검증 후 수행

계획·리뷰 에이전트는 코드를 수정하지 않는다. Terra만 선택된 슬라이스의 소스와 테스트를 수정한다. 리뷰 발견은 **Blocker now**, **Planned follow-up**, **Out of scope**로 분류한다.

## 우선순위

### Now

1. Hibernation WebSocket 전송 계층

### Later

2. 클라이언트 로컬 풀이 시간과 시작 효과
3. 파티 범위 승수와 party epoch
4. 단어 하나짜리 연속 라운드
5. 플레이어당 다중 단어 큐

### Conditional

- 접속 상태 배지: 실제 사용자 혼선이 관찰될 때
- alarm 기반 방 만료와 삭제: **slice 1 완료**
- 운영 영어 사전과 한국어 KV 캐시: 공개 배포 전 필수
- 24시간 결과 링크: 제품 요구가 확정될 때
- SSE 폴백: Python Workers WebSocket 경계가 공식 지원과 다르게 동작할 때만 재평가

아래 Later 항목은 이번 구현 슬라이스에 포함하지 않는다.

---

## Deployment readiness slice 1: Durable Object room expiry and expired clients — 완료

- `lobby`, `playing`, `finished`는 마지막 상태 변경 뒤 3분에 만료한다. 생성부터 6시간이 지나면 최근 활동과 관계없이 만료한다.
- 생성, 참여, 단어 제출, 추측 제출만 활동을 갱신한다. view, socket ticket/upgrade, socket ping은 갱신하지 않는다.
- 이전 storage에 `last_activity_at`가 없으면 `created_at`를 안전한 기본값으로 복원한다.
- 저장 뒤 목표 alarm 시각이 바뀐 경우에만 `setAlarm`한다. 이른 alarm callback은 현재 목표로 다시 예약하고, 만료 callback은 모든 socket을 `4001 ROOM_EXPIRED`로 닫은 뒤 `deleteAll()` 한다.
- 삭제된 방의 view, ticket, word, guess 및 socket upgrade는 구별 가능한 `404 { code: "ROOM_NOT_FOUND" }`를 반환한다.
- React는 이 close code 또는 `ROOM_NOT_FOUND`를 받으면 reconnect와 5초 recovery를 중지하고 local party session을 지운 뒤 만료 안내와 홈 이동 버튼을 표시한다.

### 검증 근거

- 결정적 순수 테스트: phase별 TTL, 정확한 만료 경계, 6시간 hard lifetime, 중복 alarm write 방지, 구 storage 기본값을 포함해 `npm run check`에서 40개 pytest가 통과했다.
- 실제 로컬 Python Workers alarm spike: `npx wrangler dev --local --port 8791 --var ROOM_IDLE_TTL_MS:250 --var ROOM_HARD_LIFETIME_MS:1000`로 기동해 방을 만들고 1초 뒤 authenticated view를 호출했다. 응답은 `404`와 `ROOM_NOT_FOUND`였다. 이는 짧은 TTL alarm callback dispatch와 callback의 `deleteAll()` 삭제를 확인한다.
- 사전과 ticket transport은 slice 2에서 구현한다. timing, wins, rounds, multiword는 변경하지 않았다.

---

## Now: Hibernation WebSocket 전송 계층

폴링을 서버 push로 교체한다. 단어와 추측은 계속 HTTPS로 전송하며, WebSocket은 서버에서 클라이언트로 좌석별 snapshot을 전달하고 연결 상태를 확인하는 용도로만 사용한다. 게임 규칙, 채점, 배정, 사전 검증은 변경하지 않는다.

### 수용 기준

로컬 `pywrangler dev`에서 브라우저 또는 자동화 클라이언트 두 개로 2인 방을 진행한다.

1. 두 번째 단어 제출 후 다른 클라이언트가 500ms 안에 `playing` snapshot을 받는다.
2. WebSocket이 열린 유휴 상태에서 `GET /api/rooms/{code}` 요청이 0회다.
3. 소켓 강제 종료 후 5초 안에 새 1회용 ticket으로 재연결하고 최신 snapshot을 받는다.
4. 다른 좌석의 비밀 단어, 토큰, 배정, 추측이 어떤 socket frame에도 포함되지 않는다.
5. `npm run check`와 Python Workers 배포 dry-run이 통과한다.

다섯 조건이 모두 충족되어야 완료다.

### 비목표

- WebSocket으로 단어·추측 명령 전송
- 풀이 시간, 타이머, 시작 효과
- 승수, party epoch, 다음 라운드, 다중 단어
- presence, 타이핑 표시, 접속 상태 UI
- alarm, TTL, 자동 삭제, 결과 링크
- 사전 교체와 KV 캐시
- UI 재디자인과 무관한 리팩터링
- Cloudflare 리소스 생성과 배포

### 선행 스파이크

Python Workers 로컬 런타임에서 다음을 먼저 확인한다.

- `self.ctx.acceptWebSocket(server, [tag])`
- `server.serializeAttachment(...)`
- `webSocketMessage`, `webSocketClose`, `webSocketError` Python callback dispatch
- Durable Object stub `fetch`가 101 response와 WebSocket을 보존하는지

공식 Hibernation 경계가 실제 런타임에서 동작하지 않으면 비-Hibernation으로 조용히 축소하지 않는다. 원인과 최소 재현을 남기고 **Blocker now**로 보고해 다음 방향을 결정한다.

### 프로토콜

#### 1. socket ticket

```text
POST /api/rooms/{code}/socket-ticket
Authorization: Bearer <resume token>

200 { "ticket": "<opaque token>", "expiresInMs": 30000 }
401 { "error": "세션이 유효하지 않아요.", "code": "UNAUTHORIZED" }
```

- ticket은 128비트 이상의 무작위 값이며 한 번만 쓸 수 있다.
- Room storage에는 SHA-256 hash, `partySeatId`, 만료 시각만 저장한다.
- 원문 ticket은 응답에만 존재하고 로그와 WebSocket query 기록에서 제거한다.
- 발급과 소비 때 만료 ticket을 정리한다.

#### 2. WebSocket upgrade

```text
GET /api/rooms/{code}/socket
Upgrade: websocket
Sec-WebSocket-Protocol: roundword.v1.<opaque token>

101 Switching Protocols
Sec-WebSocket-Protocol: roundword.v1.<opaque token>
401: 누락, 만료, 재사용
```

Worker는 upgrade request를 같은 방 Durable Object의 `fetch`로 전달한다. 기존 JSON-string RPC는 WebSocket 전달에 사용하지 않는다.

ticket은 URL query가 아니라 단 하나의 versioned subprotocol 값으로만 전송한다. DO는 이 값을 엄격히 parse해 ticket을 소비하고, 같은 값을 101에 echo한다. ticket과 protocol header를 로그에 남기지 않는다.

#### 3. frame

서버에서 클라이언트로 보내는 JSON frame:

```json
{ "type": "room_snapshot", "v": 1, "room": {} }
```

연결 직후 한 번, 방 상태가 바뀔 때마다 한 번 보낸다. `room`은 기존 `Room._public_view(room, seat)`의 좌석별 결과다. 공통 snapshot을 브로드캐스트해서는 안 된다.

클라이언트는 `{"type":"ping"}`만 보낼 수 있고 서버는 `{"type":"pong","v":1}`으로 답한다. 알 수 없는 frame은 상태를 바꾸지 않는다.

#### 4. reconnect

- 0.5초, 1초, 2초, 4초, 최대 8초 지수 backoff와 작은 jitter를 적용한다.
- 401 ticket 발급 오류에서는 무한 재연결하지 않고 세션 오류를 표시한다.
- WebSocket이 열려 있지 않을 때만 5초 HTTP snapshot 복구를 허용한다.
- WebSocket이 열리는 즉시 HTTP 복구 timer를 중지한다.
- 재연결 뒤 과거 이벤트를 추정하지 않고 첫 `room_snapshot`을 권위 상태로 사용한다.

### 상태 수명

ticket:

```text
missing -> issued -> consumed and deleted
                -> expired and purged
```

socket:

```text
connecting -> open -> hibernated -> open
open or hibernated -> closed -> new ticket -> connecting
```

방 phase인 `lobby -> playing -> finished`는 변경하지 않는다.

### 파일별 변경

- `src/roundword/realtime.py` 신규
  - `TicketRecord`
  - 시간 주입형 ticket 발급·소비·정리 순수 함수
  - versioned snapshot frame 생성
- `src/roundword/models.py`
  - `RoomState.tickets` 추가
  - ticket 필드가 없는 기존 storage를 빈 값으로 복원
- `src/roundword/room.py`
  - `issue_socket_ticket` RPC
  - WebSocket upgrade용 `fetch`
  - Hibernation callback과 좌석별 `_broadcast`
  - 저장 성공 후 상태 변경 메서드에서 broadcast
- `src/entry.py`
  - `/socket-ticket`과 `/socket` 라우트
  - upgrade header 검증과 Durable Object `fetch` 전달
- `src/app/types.ts`
  - `SocketFrame`, `ConnectionState`
- `src/app/api.ts`
  - ticket 발급 함수
- `src/app/useRoomSocket.ts` 신규
  - 연결, snapshot 적용, reconnect, HTTP 복구, cleanup
- `src/app/App.tsx`
  - 1.5초 polling 제거
  - `useRoomSocket` 사용
- `tests/test_realtime.py` 신규
  - ticket과 frame 보안 회귀 테스트
- `docs/architecture.md`, `README.md`
  - 구현 완료 범위와 실제 프로토콜 반영

`wrangler.jsonc`와 게임 규칙 파일은 변경하지 않는다. 실제 런타임 스파이크에서 필수 compatibility flag가 확인될 때만 최소 변경을 허용하고 이유를 기록한다.

### 결정적 자동 테스트

1. ticket은 한 번만 소비된다.
2. 29,999ms에는 유효하고 30,001ms에는 만료된다.
3. 만료 ticket 정리 후 storage가 증가하지 않는다.
4. 저장 record에 ticket 원문이 없다.
5. 세 좌석 각각의 snapshot JSON에 다른 좌석의 `word`, `tokens`, `answer_seat_id`, guesses가 없다.
6. ticket 필드가 없는 기존 Room storage가 복원된다.
7. 알 수 없는 client frame이 방 상태를 바꾸지 않는다.
8. 기존 한글 분해, 반복 채점, derangement 테스트가 그대로 통과한다.

### 수동·통합 확인

- 2인 push 지연과 열린 연결에서 polling 0회
- 강제 종료 뒤 자동 복구
- ticket 없이 socket 직접 호출 시 거절
- 같은 ticket 재사용 거절
- `pywrangler dev` 전체 2인 게임 완주
- `pywrangler deploy --dry-run`

### 주요 위험

- **Blocker now: Python Hibernation API 불일치.** 공식 문서와 로컬 callback 이름 또는 FFI가 다르면 최소 재현과 함께 중단한다.
- **Blocker now: 좌석별 payload 누출.** 다른 좌석의 비밀 데이터가 frame에 들어가면 완료할 수 없다.
- **Blocker now: 101 response 소실.** Worker와 DO 사이 `fetch`가 upgrade를 보존하지 못하면 원시 JS request/response FFI 경계를 확인한다.
- **Planned follow-up: 방 만료.** 공개 배포 전 alarm cleanup을 별도 슬라이스로 구현한다.
- **Out of scope: 공개 랭킹 부정행위.** 이 프로젝트는 영구 신원과 공개 경쟁 기록을 만들지 않는다.

---

## Now: 클라이언트 풀이 시간, 시작 효과, 순위

- `lobby -> playing` 전환 시 서버가 `roundId`를 생성하고 1.2초 시작 오버레이를 보여준다.
- 같은 탭 재접속은 `sessionStorage(roomCode+partySeatId+roundId)`의 시작 시각으로 오버레이/입력 게이트를 재개한다.
- 새 탭이나 sessionStorage 손실 시에는 1.2초 게이트 뒤 본인의 마지막 승인 `elapsedMs` 이상에서 다시 시작한다. 이 값은 다른 좌석에 노출하지 않는다.
- 정답 제출 시 클라이언트가 샘플링한 정수 `elapsedMs`를 함께 전송한다.
- 서버는 `elapsedMs` 타입/범위(`0..21,600,000`) 및 좌석별 단조(non-decreasing)만 검증한다.
- 순위는 solved만 대상으로 `finishElapsedMs` 오름차순으로 계산하고 동일 시간은 공동 순위를 적용한다.
- DNF는 실시간 view에서 `rank: null`, `outcome: exhausted`, `finishElapsedMs`로 노출한다.
- 확정된 중간 기록과 순위는 모든 참가자가 끝나기 전에도 실시간 view에 노출한다.
- 클라이언트 타이머/순위는 현재 파티의 승수 계산에만 사용한다.

## Later 3: 파티 범위 승수

- 현재 party epoch의 유효한 클라이언트 풀이 시간으로 가장 빠른 정답자를 정한다.
- 공동 1위는 모두 1승을 얻는다.
- 멤버 이탈·새 합류·다음 라운드의 KST 날짜 변경 시 새 party epoch와 임시 좌석을 발급하고 승수를 0으로 초기화한다.
- 단순 재접속은 파티 변경이 아니다.
- 승수는 방과 함께 삭제하며 외부 전적 DB에 복사하지 않는다.

## Later 4: 단일 단어 연속 라운드

- `intermission` phase를 추가한다.
- 결과에서 같은 방과 설정을 유지하고 새 단어 제출로 돌아간다.
- guesses, finished, answer assignment를 라운드마다 초기화한다.
- party wins는 같은 party epoch에서 유지한다.

## Later 5: 다중 단어 큐

- `wordsPerPlayer=2..10`을 추가한다.
- 퍼즐마다 독립적인 균등 derangement를 만든다.
- 한 퍼즐 결과를 짧게 보여준 뒤 다음 퍼즐을 연다.
- 큐 중 새 참가를 받지 않고 중도 이탈자는 남은 퍼즐을 abandoned 처리한다.

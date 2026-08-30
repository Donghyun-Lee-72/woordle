# Architecture

## 목표

RoundWord는 사용자의 물리 서버에 상시 게임 프로세스를 두지 않고 Cloudflare 엣지에서 작은 친구방을 운영한다. 방마다 상태 변경을 한곳에서 직렬 처리하고, 비밀 단어와 전체 배정표는 게임 종료 전 브라우저에 보내지 않는다.

```mermaid
flowchart LR
    Browser[React browser client] -->|Static files and HTTPS commands| Worker[Python Worker]
    Browser <-->|WebSocket events| Room[Room Durable Object]
    Worker -->|Validated state command| Room
    Worker -->|GET exact headword check| Ko[stdict.korean.go.kr]
    Worker -->|POST exact title check| En[en.wiktionary.org]
    Room --> Storage[Durable Object storage]
```

## 책임 분리

### React 브라우저

- 생성, 참여, 로비, 보드, 결과 화면을 렌더링한다.
- 상태 변경은 Hibernation WebSocket의 좌석별 snapshot으로 받는다.
- WebSocket이 닫힌 동안에만 5초 snapshot 복구를 허용한다.
- 진행 중에는 정답, 다른 플레이어의 추측, 전체 배정표를 받지 않는다.
- 종료 snapshot은 로컬 최근 기록에 최대 20판까지 저장한다.

### Python Worker

- 공개 HTTP API를 라우팅한다.
- 이름, 방 설정, 단어 형식을 검증한다.
- 한국어는 키가 설정되면 국립국어원 표준국어대사전 Open API의 정확한 표제어로 검증하고, 영어는 Wikimedia Wiktionary의 정확한 page title과 `==English==` marker를 요구한다.
- 검증 완료된 정규화 단어와 토큰만 Room Durable Object에 넘긴다.
- 사전 키와 resume token을 응답·로그에 노출하지 않는다.

### Room Durable Object

- 하나의 4자리 방 코드에 대한 유일한 상태 권위자다.
- 정원 변경, 임시 좌석, 준비 상태, 방장 시작, 비밀 단어, 배정, 추측, 종료와 다음 판 초기화를 직렬 처리한다.
- storage에 복구 가능한 상태를 기록한다.
- Hibernation WebSocket을 수용하고 좌석별 공개 snapshot만 브로드캐스트한다.
- 라운드별 `roundId`를 생성해 모든 좌석 snapshot에 노출한다.

## 실시간성과 부하

참가자당 WebSocket 하나를 사용한다. Durable Object Hibernation은 연결을 유지하면서 비활성 객체를 메모리에서 내릴 수 있다. 따라서 별도 Node WebSocket 서버나 Redis가 필요하지 않고, 사용자의 물리 서버도 게임 트래픽을 받지 않는다.

단어와 추측은 사전 검증이 필요하므로 HTTPS 명령으로 Worker에 보낸다. 참가 상태, 준비, 라운드 시작, 진행률, 종료는 WebSocket으로 전달한다. 연결 복구 시에는 이벤트를 추정하지 않고 최신 snapshot을 다시 요청한다.

## 권위와 신뢰 경계

- 서버 권위: 방 상태, 사전 승인, 토큰 분해, 채점, 배정, 시도 횟수
- 클라이언트 권위: 시작 오버레이 시점 기준의 플레이 타이머/마지막 제출 경과시간(순위 산정), 시작 오버레이 화면
- 클라이언트 풀이 시간은 현재 파티의 라운드 순위와 승수에만 사용한다.
- 같은 탭에서 같은 `roundId` 재접속 시 sessionStorage에 남은 타이머 원점으로 오버레이 없이 타이머를 재개한다.
- 새 탭처럼 sessionStorage가 없으면 1.2초 게이트를 다시 보여주되, 인증된 본인에게만 공개되는 `selfLastElapsedMs` 이상에서 타이머를 이어 간다. 이는 서버 시각 보정이 아니라 마지막으로 승인한 클라이언트 경과시간의 단조성 보존이다.
- 완료된 참가자의 중간 기록과 순위는 진행 중에도 공개 snapshot에 반영된다.
- Durable Object는 외부 사전을 호출하지 않는다. 긴 외부 요청이 방 상태 락을 점유하지 않게 하기 위함이다.

## WebSocket 연결

1. resume token으로 30초 유효한 1회용 socket ticket을 HTTPS로 받는다.
2. 브라우저는 query 없는 `/socket`에 `Sec-WebSocket-Protocol: roundword.v1.<ticket>` 하나로 방 Durable Object에 WebSocket을 연결한다.
3. 서버는 ticket을 즉시 소모하고 socket attachment에 임시 `partySeatId`만 저장한다.
4. Hibernation 뒤에는 attachment와 storage snapshot으로 연결 상태를 복구한다.
5. 재접속 시 새 ticket과 최신 `room_snapshot`을 사용한다.

Ticket 원문은 ticket 발급 응답과 upgrade subprotocol에만 있고, Durable Object storage에는 SHA-256 hash와 좌석, 만료 시각만 남는다. 선택한 subprotocol은 101 response에서 echo한다. `acceptWebSocket`의 tag 인수는 Pyodide `to_js([seat_id])`로 만든 JavaScript Array를 사용한다. 각 상태 저장 뒤 attachment로 좌석을 찾아 해당 좌석의 공개 view만 전송한다.

## 외부 사전 경계

단어 제출마다 Worker는 해당 단어와 고정된 검색 매개변수만 선택된 사전에 전송한다. 한국어 표준국어대사전 응답에서는 정확한 표제어 존재만 읽고 뜻풀이·용례·멀티미디어는 사용하지 않는다. 요청당 timeout을 두고 최대 한 번만 재시도한다. timeout, 5xx, 잘못된 JSON은 `DictionaryUnavailable`으로 분리해 HTTP 503으로 반환한다. 확인된 부재 또는 정확한 표제어 불일치는 HTTP 400이다. room word가 만료 뒤 사라지도록 사전 결과는 module, Durable Object, KV 어느 곳에도 캐시하지 않는다.

## Python 런타임 주의점

Cloudflare Python Workers는 2026년 8월 현재 beta다. 이 프로젝트는 공식 `workers-py`, `workers-runtime-sdk`, `pywrangler` 도구를 사용한다. 배포 전 compatibility date, Durable Objects Python API, WebSocket close-frame 동작을 공식 문서에서 다시 확인한다.

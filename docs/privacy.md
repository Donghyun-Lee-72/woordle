# Privacy and data lifetime

RoundWord는 계정, 영구 참가자 ID, 교차 파티 프로필을 만들지 않는다.

> 방 자동 만료와 삭제는 구현되어 있다. 서버 결과 링크 저장소는 없으며, 종료 결과의 로컬 기록은 브라우저 안에만 남는다.

## 임시 데이터

네트워크 요청과 WebSocket 연결을 현재 좌석에 연결하기 위해 무작위 `partySeatId`와 resume token을 발급한다.

- `partySeatId`는 현재 파티에서만 의미가 있다.
- resume token은 브라우저에 보관하고 서버에는 SHA-256 해시만 저장한다.
- 닉네임을 과거 파티와 연결하지 않는다.
- 멤버가 바뀌어 새로운 party epoch가 시작되면 좌석과 token을 재발급한다.
- 방 만료 시 좌석, token, 단어, 추측과 타이밍/순위 결과를 서버에서 삭제한다.
- 라운드 시작 시 클라이언트는 `sessionStorage`에 `roomCode+partySeatId+roundId` 단위로 `startedAtEpochMs`를 저장한다.
- 같은 탭에서의 재접속/리커버리는 저장된 타이머 원점을 재사용해 오버레이 없이 이어 간다.
- 새 탭처럼 sessionStorage가 없으면 시작 효과를 다시 표시하고, 서버가 인증된 본인에게만 돌려주는 마지막 승인 경과시간 이상에서 이어 간다. 다른 참가자의 마지막 경과시간은 공개하지 않는다.
- 별도 영구 식별자(계정/디바이스 영구 ID)는 발급하지 않는다.
- 게임 종료 snapshot을 받은 브라우저는 출제어, 배정, 추측, 순위가 포함된 결과를 `localStorage`에 최근 20판까지 저장한다. 이는 서버로 재전송되지 않으며 브라우저 저장소를 지우면 함께 사라진다.

## 방 삭제와 보존 기간

- 로비와 진행 중인 방은 마지막 활동 뒤 3분 동안만 보관한다.
- 끝난 방은 마지막 활동 뒤 3분 동안만 보관한다.
- 어떤 상태이든 방 생성 뒤 최대 6시간까지만 보관한다.
- 만료 시 alarm callback은 연결된 socket을 닫고, pending alarm을 제거한 뒤 Room Durable Object storage 전체를 `deleteAll()`로 삭제한다.
- 로컬·staging의 TTL 환경 변수는 이 기간을 더 짧게 만들 수만 있으며, 더 길게 만들 수 없다.

## 방 안에 저장되는 데이터

- 표시 이름
- 준비와 연결 상태
- 비밀 단어와 자모 또는 글자 토큰
- 서버가 만든 배정
- 추측과 색 판정

비밀 단어와 추측은 게임 복구를 위해 Room Durable Object storage에 들어가지만 구조화 로그나 분석 시스템으로 복사하지 않는다.

## 외부 사전 제공자 공개

운영 검증 시 비밀 단어와 추측 단어는 공개 Wikimedia Wiktionary에 전송된다. 한국어 단어는 `ko.wiktionary.org`, 영어 단어는 `en.wiktionary.org`에 POST하며, 전송 내용은 그 단어와 Action API 검증 매개변수뿐이다. 방 코드, 표시 이름, resume token, socket ticket, 다른 방 데이터는 이 요청에 포함하지 않는다. 응답과 검증 결과는 캐시하거나 장기 보관하지 않는다.

## 결과와 공개 시점

진행 중에는 본인의 추측과 공개 순위만 전송한다. 모든 참가자가 끝난 뒤에만 전체 출제어, 배정, 추측을 참가자에게 공개한다. 서버 결과 링크 저장소는 구현하지 않았다.

## 명시적으로 수집하지 않는 것

- 이메일과 소셜 계정
- 기기 fingerprint
- 광고 식별자
- 영구 승수와 장기 랭킹
- 서버의 파티 간 참가자 행동 이력

운영 로그에는 비밀 단어, 추측, resume token, socket ticket, WebSocket protocol header, 요청 query를 남기지 않는다.

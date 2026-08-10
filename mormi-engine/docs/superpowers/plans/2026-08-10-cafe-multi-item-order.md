# Cafe Multi-Item Order Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 모르미 1개와 아이 1~3개의 메뉴를 동일 주문으로 연결해 총액 덧셈과 10,000원 거스름돈 뺄셈까지 완주하게 한다.

**Architecture:** `scripts/build_cafe_content.py`가 6개 메뉴판과 모든 선택 조합의 합계·거스름돈을 variant에 생성한다. `mormi_engine/cafe.py`는 정렬된 선택 키로 사전 계산 주문을 조회하고 상태에 저장하며, 정적 앱은 선택 전용 메뉴판 구도와 주문·결제 구도를 같은 카페 안의 카메라 이동처럼 렌더한다.

**Tech Stack:** Python 3.14, FastAPI, pytest, vanilla JavaScript/CSS, GPT Image assets

## Global Constraints

- 산수 판정과 파생값 계산에 LLM을 사용하지 않는다.
- 아이 선택은 1~3개, 전체 주문은 2~4개다.
- 메뉴판은 6개이며 음료 3개 이상, 디저트 2개 이상이다.
- 예산 초과는 오답·사다리 하강으로 기록하지 않는다.
- 320×568, 375×812, 460×900 모바일 화면을 지원한다.
- 기존 분수 흐름과 무관한 파일은 수정하지 않는다.

---

### Task 1: 사전 계산 주문 variant

**Files:**
- Modify: `scripts/build_cafe_content.py`
- Regenerate: `content/cafe.json`
- Modify: `tests/test_cafe.py`

**Interfaces:**
- Produces: `variant.board: list[MenuItem]`, `variant.orders: dict[str, Order]`, `variant.standalone_order: Order`
- `Order = {user_picks, items, total, change, over_budget}`

- [ ] `tests/test_cafe.py`에 모든 pay/remix variant가 6개 메뉴, 음료 3개 이상, 디저트 2개 이상, 1~3개 선택 조합의 정확한 합계·거스름돈을 갖는 테스트를 작성한다.
- [ ] 정확한 테스트만 실행해 기존 단일 선택 variant 때문에 실패하는 것을 확인한다.
- [ ] `order_key(ids)`와 `build_orders(board, mormi_pick)`를 생성기에 추가하고 pay/remix variant를 6개 메뉴판으로 교체한다.
- [ ] 독립 change variant를 2~4개 주문 항목과 `total`, `change`로 교체한다.
- [ ] 생성기를 실행해 `content/cafe.json`을 다시 만들고 테스트를 통과시킨다.

### Task 2: 결정형 다중 선택 상태머신

**Files:**
- Modify: `mormi_engine/cafe.py`
- Modify: `tests/test_cafe.py`

**Interfaces:**
- Consumes: `inp.picks: list[str]`, `variant.orders`
- Produces: `state.picked = {user_picks, order_items, order_key, _sum, _change}`

- [ ] 0개·4개·중복·없는 ID를 거부하고 1~3개 유효 선택을 받는 실패 테스트를 작성한다.
- [ ] `menu_multi` 판정과 canonical key 조회가 없어서 실패함을 확인한다.
- [ ] `_judge`에 `multi_pick`을 추가하고 사전 계산된 주문만 승인한다.
- [ ] 유효 주문을 상태에 저장하고 `_vals`가 합계·거스름돈·주문 항목을 후속 비트에 전달하도록 구현한다.
- [ ] 예산 초과 시 선택을 보존하고 도움 횟수·오답 횟수·사다리를 증가시키지 않는 테스트와 구현을 완료한다.
- [ ] receipt/money view가 동일한 `items` 배열과 합계를 반환하는 테스트와 구현을 완료한다.

### Task 3: 리믹스와 독립 거스름돈 연결

**Files:**
- Modify: `scripts/build_cafe_content.py`
- Modify: `mormi_engine/cafe.py`
- Modify: `tests/test_cafe.py`

**Interfaces:**
- Consumes: Task 1 `Order`, Task 2 `state.picked`
- Produces: remix의 choose→sum→change 동일 주문, standalone change의 `order_items`

- [ ] 리믹스에서 선택한 ID·항목·합계가 change 비트까지 같은지 실패 테스트를 작성한다.
- [ ] 독립 change 시작 view가 2~4개 주문과 `10000-total` 정답을 사용하는 실패 테스트를 작성한다.
- [ ] 콘텐츠의 number expect key를 `_sum`, `_change`로 통일하고 standalone variant 값을 view에 공급한다.
- [ ] 두 테스트와 기존 해금·사다리 테스트를 통과시킨다.

### Task 4: 여섯 메뉴 선택 UI

**Files:**
- Modify: `cafe/index.html`
- Modify: `cafe/cafe-scenes.js`
- Modify: `cafe/cafe-scenes.css`
- Modify: `tests/test_cafe.py`

**Interfaces:**
- Consumes: `input='menu_multi'`, `view.board`, `view.mormi_pick`, `view.selected`
- Produces: `/cafe/turn` payload `{picks: string[], viaTap: true}`

- [ ] 정적 계약 테스트에 `menu_multi`, 최대 3개, 선택 해제, 확인 버튼, `aria-pressed` 요구를 추가하고 실패를 확인한다.
- [ ] 로컬 선택 Set을 구현해 1~3개 토글, 모르미 메뉴 비활성, 네 번째 선택 안내, 확인 버튼 활성화를 만든다.
- [ ] API 응답의 선택 목록을 복원해 예산 초과 후에도 선택이 사라지지 않게 한다.
- [ ] 메뉴판을 2열 3행, 56px 이상 터치 영역, 키보드 포커스로 스타일링하고 계약 테스트를 통과시킨다.

### Task 5: 주문·영수증·결제 장면

**Files:**
- Modify: `cafe/cafe-scenes.js`
- Modify: `cafe/cafe-scenes.css`
- Add: `cafe/assets/bg-menu-board-close.png`
- Add: `cafe/assets/menu-lemonade.png`
- Modify: `scripts/gen_assets.py`
- Modify: `tests/test_cafe.py`

**Interfaces:**
- Consumes: `view.items`, `view.total`, `view.allowance`
- Produces: 선택 장면, 합계 장면, 계산대 장면의 동일 주문 시각화

- [ ] 2개와 4개 주문에서 모든 항목이 렌더되고 주문에 없는 소품이 없는 정적 테스트를 먼저 작성한다.
- [ ] 같은 카페의 큰 빈 메뉴판 근접 구도와 투명 레모네이드 아이콘을 생성하고 생성 기록을 남긴다.
- [ ] 선택 장면에 근접 메뉴판 배경을 적용하고 합계 장면 쟁반에 2~4개 항목을 자동 배치한다.
- [ ] 영수증에 각 가격을 세로로 표시하고 입력 전 총액을 숨긴다.
- [ ] 계산대에 같은 항목·총액·10,000원 지폐를 유지하고 320/375/460px 반응형 규칙을 완성한다.

### Task 6: 공개 배포 안전 기본값

**Files:**
- Modify: `mormi_engine/api.py`
- Modify: `.env.example`
- Modify: `tests/test_api.py`

**Interfaces:**
- Consumes: `MORMI_ALLOWED_ORIGINS`, `MORMI_TEACHER_TOKEN`
- Produces: 제한된 CORS와 토큰 보호 교사 리포트

- [ ] 허용되지 않은 origin과 토큰 없는 교사 기록 요청이 거부되는 실패 테스트를 작성한다.
- [ ] CORS를 환경변수 목록으로 제한하고 기본값을 localhost로 설정한다.
- [ ] 교사 리포트에 bearer token 검증을 추가하고 예시 환경변수를 문서화한다.
- [ ] API 전체 테스트를 통과시킨다.

### Task 7: 반복 검증과 출시 점검

**Files:**
- Modify: `evals/eval_run.py`
- Add: `docs/reports/2026-08-10-cafe-multi-item-order.md`

**Interfaces:**
- Produces: 테스트·평가·브라우저 검증 결과와 잔여 위험 목록

- [ ] 평가 하네스에 1개·3개 선택, 예산 초과 후 수정, 맞춤법 입력, 욕설 3회 종료 경로를 추가한다.
- [ ] 전체 pytest와 JavaScript 문법 검사를 실행한다.
- [ ] 320×568, 375×812, 460×900에서 단독 pay/change와 remix를 각각 두 번 완주한다.
- [ ] 콘솔 오류, 깨진 이미지, 터치 겹침, 주문 불일치, 발화 50자 초과를 기록하고 발견한 문제마다 실패 테스트를 추가해 수정한다.
- [ ] 최종 평가 리포트에 실행 명령, 통과 수, 시각 검증 화면, 배포 전 필요한 비밀값을 기록한다.


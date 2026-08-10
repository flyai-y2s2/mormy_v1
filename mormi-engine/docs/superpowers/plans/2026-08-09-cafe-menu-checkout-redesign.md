# Cafe Menu Checkout Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 깨지는 메뉴 카드와 공중에 뜬 계산 요소를 큰 고정 메뉴판과 실제 결제 구도로 교체한다.

**Architecture:** 기존 `renderMenuScene`과 `renderMoneyScene`의 API 입력은 유지하고, 전용 v2 배경과 투명 손 소품을 사용한다. 메뉴는 고정된 2열 CSS grid, 계산은 트레이·POS·손의 세 앵커로 렌더링한다.

**Tech Stack:** Vanilla JavaScript, CSS, FastAPI static assets, pytest, GPT Image

## Global Constraints

- 산수 판정과 API 입력 모드는 변경하지 않는다.
- 메뉴 이름·가격은 14px 이상, 터치 높이는 56px 이상이다.
- 상품·가격·숫자는 배경 이미지에 굽지 않는다.
- 320×568, 375×812, 460×900에서 겹치지 않는다.

### Task 1: 레이아웃 계약 테스트

- [ ] `tests/test_cafe.py`에 큰 고정 메뉴판, 2열 grid, 최소 글자·터치 크기, 손 소품, 중복 문구 제거 테스트를 작성한다.
- [ ] 테스트를 실행해 기존 구현에서 실패하는지 확인한다.

### Task 2: 이미지 에셋 재제작

- [ ] 기존 주문대 배경을 기준으로 큰 단일 빈 메뉴판이 있는 `bg-order-counter-v2.png`를 생성한다.
- [ ] 지폐를 든 아이 손을 크로마키 배경으로 생성하고 투명 PNG `hand-bill-10000.png`로 변환한다.
- [ ] 두 에셋을 모바일 크기로 최적화하고 생성 프롬프트를 `scripts/gen_assets.py`에 기록한다.

### Task 3: 메뉴·계산 렌더러 교체

- [ ] `cafe-scenes.js`에서 메뉴 행에 `aria-pressed`를 추가하고 v2 배경을 사용한다.
- [ ] `cafe-scenes.css`의 메뉴를 고정 2열 grid와 56px 행으로 교체한다.
- [ ] 계산 화면을 트레이 상품, POS 가격, 지폐 든 손 앵커로 재배치하고 장면 내부 안내 문구를 제거한다.
- [ ] 320px 반응형 규칙을 추가한다.

### Task 4: 검증

- [ ] 새 계약 테스트와 전체 pytest를 실행한다.
- [ ] JavaScript 문법을 검사한다.
- [ ] localhost에서 메뉴 선택과 거스름돈 화면을 스크린샷으로 확인한다.

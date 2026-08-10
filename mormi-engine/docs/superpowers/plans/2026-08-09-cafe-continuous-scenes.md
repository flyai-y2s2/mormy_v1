# Cafe Continuous Scenes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 스테이지 2~5를 기존 줄 서기 장면과 동일한 카페 안에서 카메라만 이동하는 통합 장면으로 만든다.

**Architecture:** `cafe-scenes.js`가 API의 기존 `view` 값을 받아 메뉴 벽, 주문대, 트레이·영수증, 계산대 장면을 생성한다. 배경은 동일 카페의 네 구도이며 상품·가격·개수는 HTML 오버레이로 렌더링한다. 리믹스는 독자 마크업 없이 스테이지 1~4 렌더러를 재사용한다.

**Tech Stack:** FastAPI 정적 파일 서빙, 바닐라 JavaScript, CSS, pytest, Pillow, GPT 이미지 생성

## Global Constraints

- 기존 `bg-queue.png`의 민트 카운터, 갈색 머리·초록 앞치마 직원, 크림·민트·코랄·밝은 원목 색을 유지한다.
- 가변 숫자, 가격, 상품 개수, 메뉴 텍스트를 배경 이미지에 넣지 않는다.
- 산수 판정과 파생값 계산은 기존 Python 엔진만 담당한다.
- 모든 조작 대상은 최소 48×48px이며 320×568, 375×812, 460×900에서 동작한다.
- 장면 전환은 300~500ms이며 `prefers-reduced-motion`에서는 투명도 전환만 사용한다.
- 이미지 실패 시 CSS 배경과 텍스트 상품 타일로 대체한다.

---

### Task 1: 통합 장면 계약 테스트

**Files:**
- Modify: `tests/test_cafe.py`

**Interfaces:**
- Consumes: 기존 `view.kind` 값 `tally`, `menu`, `receipt`, `money`, `lines`
- Produces: 새 모듈과 에셋이 지켜야 할 정적 계약

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_continuous_cafe_scene_module_contract():
    js = (ROOT / "cafe" / "cafe-scenes.js").read_text(encoding="utf-8")
    for name in ("renderCafeScene", "renderTallyScene", "renderMenuScene",
                 "renderReceiptScene", "renderMoneyScene", "sceneSeed"):
        assert name in js
    assert "window.MormiCafeScenes" in js

def test_continuous_scene_assets_exist_and_are_mobile_sized():
    for name in ("bg-menu-wall.png", "bg-order-counter.png",
                 "bg-checkout-close.png", "bg-cafe-ending.png"):
        path = ROOT / "cafe" / "assets" / name
        assert path.exists()
        with Image.open(path) as image:
            assert image.width <= 640 and image.height <= 900

def test_legacy_detached_cards_are_not_used_by_render_view():
    html = (ROOT / "cafe" / "index.html").read_text(encoding="utf-8")
    render = html[html.index("function renderView"):html.index("function renderInputs")]
    assert "MormiCafeScenes.renderCafeScene" in render
    for legacy in ('sceneTop("bg-menu"', 'class="tally"',
                   'class="receipt"', 'class="money"'):
        assert legacy not in render
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `pytest tests/test_cafe.py -k "continuous or legacy_detached" -v`  
Expected: 새 JS·배경이 없어 FAIL

- [ ] **Step 3: 테스트 이름과 경로가 실제 프로젝트 루트를 올바르게 가리키는지 정리**

- [ ] **Step 4: 다시 실행해 구현 부재 때문에만 실패하는지 확인**

Run: `pytest tests/test_cafe.py -k "continuous or legacy_detached" -v`

### Task 2: 같은 카페의 카메라 구도 이미지 생성

**Files:**
- Create: `cafe/assets/bg-menu-wall.png`
- Create: `cafe/assets/bg-order-counter.png`
- Create: `cafe/assets/bg-checkout-close.png`
- Create: `cafe/assets/bg-cafe-ending.png`
- Modify: `scripts/gen_assets.py`
- Modify: `cafe/assets/README.md`

**Interfaces:**
- Consumes: `cafe/assets/bg-queue.png` 스타일·공간 기준
- Produces: 숫자와 상품이 비어 있는 네 개의 3:4 장면 배경

- [ ] **Step 1: 기존 `bg-queue.png`를 시각 기준 이미지로 확인**

- [ ] **Step 2: 생성 목록과 프롬프트 기록 테스트 추가**

```python
def test_asset_generator_documents_continuous_backgrounds():
    for name in ("bg-menu-wall", "bg-order-counter",
                 "bg-checkout-close", "bg-cafe-ending"):
        assert name in generator.ITEMS
        assert generator.max_side_for(name) == 768
```

- [ ] **Step 3: 테스트 실패 확인**

Run: `pytest tests/test_cafe.py -k asset_generator_documents_continuous -v`

- [ ] **Step 4: 기존 배경을 참조해 네 이미지를 각각 생성**

각 프롬프트에는 동일 직원·카운터·벽·창·조명·팔레트 불변 조건과 `no people except employee, no products, no prices, no numbers, no text, no UI`를 넣는다.

- [ ] **Step 5: 생성 결과를 프로젝트 경로로 복사하고 Pillow로 최대 긴 변 768px, PNG 최적화**

- [ ] **Step 6: 네 이미지를 직접 확인해 직원과 공간이 이어지는지 검사**

- [ ] **Step 7: 생성 프롬프트와 재생성 경로를 `gen_assets.py`, `README.md`에 기록**

- [ ] **Step 8: 에셋 테스트 통과 확인**

Run: `pytest tests/test_cafe.py -k "continuous_scene_assets or asset_generator_documents_continuous" -v`

### Task 3: 통합 장면 렌더러 구현

**Files:**
- Create: `cafe/cafe-scenes.js`
- Create: `cafe/cafe-scenes.css`
- Modify: `tests/test_cafe.py`

**Interfaces:**
- Consumes: `renderCafeScene(view, uiState)`에서 기존 API `view`와 `{seed, pick, input, ladder}`
- Produces: `{html, bind(root, handlers), scene}` 형태의 렌더 결과

- [ ] **Step 1: 결정형 배치와 각 장면 계약 테스트 작성**

```python
def test_scene_renderer_keeps_variable_values_in_overlays():
    js = cafe_scene_source()
    for token in ("view.items_a", "view.items_b", "view.board",
                  "view.mormi_pick", "view.price", "view.change"):
        assert token in js
    assert "data-pick" in js
    assert "sceneSeed" in js
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `pytest tests/test_cafe.py -k scene_renderer -v`

- [ ] **Step 3: 공통 shell과 seed 함수 구현**

```javascript
function sceneSeed(seed, kind) { return hash(`${seed}:${kind}`); }
function renderCafeScene(view, uiState = {}) {
  const renderers = {tally: renderTallyScene, menu: renderMenuScene,
                     receipt: renderReceiptScene, money: renderMoneyScene};
  return renderers[view.kind](view, uiState);
}
```

- [ ] **Step 4: 메뉴 세기 장면 구현**

음료는 벽 메뉴 슬롯, 디저트는 진열장 슬롯에 배치하고 `ladder === 2` 또는 `badges === "all"`일 때만 번호를 표시한다.

- [ ] **Step 5: 메뉴 선택 장면 구현**

상품 전체가 48px 이상 탭 영역이며 모르미 선택, 사용자 선택, 가격을 각각 데이터 속성과 시각 표식으로 표현한다.

- [ ] **Step 6: 트레이·영수증 장면 구현**

두 상품과 가격을 카운터 위 트레이에 놓고 작은 영수증 오버레이를 같은 장면 안에 표시한다.

- [ ] **Step 7: 계산대 장면 구현**

상품, 가격, 10,000원 지폐, 필요 시 동전 힌트를 같은 카운터 위에 배치한다.

- [ ] **Step 8: 반응형 CSS와 폴백 구현**

320px에서도 메뉴 슬롯과 계산대 요소가 겹치지 않게 하고 이미지 실패 시 `.cafe-scene--fallback`을 표시한다.

- [ ] **Step 9: 렌더러 테스트 통과 확인**

Run: `pytest tests/test_cafe.py -k "continuous_cafe_scene_module_contract or scene_renderer" -v`

### Task 4: 기존 앱과 통합하고 리믹스 재사용

**Files:**
- Modify: `cafe/index.html`
- Modify: `mormi_engine/api.py`
- Modify: `tests/test_cafe.py`

**Interfaces:**
- Consumes: `window.MormiCafeScenes.renderCafeScene(view, state)`
- Produces: 기존 `send()`와 상품 선택 이벤트를 그대로 사용하는 화면

- [ ] **Step 1: CSS·JS 정적 경로와 API 서빙 테스트 작성**

```python
def test_cafe_page_loads_continuous_scene_assets(client):
    html = client.get("/cafe").text
    assert 'href="/cafe/assets/cafe-scenes.css"' in html
    assert 'src="/cafe/assets/cafe-scenes.js"' in html
    assert client.get("/cafe/assets/cafe-scenes.js").status_code == 200
```

- [ ] **Step 2: 테스트 실패 확인**

Run: `pytest tests/test_cafe.py -k cafe_page_loads_continuous -v`

- [ ] **Step 3: FastAPI에 두 정적 파일 경로 추가**

- [ ] **Step 4: `index.html`에 CSS·JS 로드 추가**

- [ ] **Step 5: `renderView()`의 `tally`, `menu`, `receipt`, `money` 분기를 공통 렌더러 호출로 교체**

```javascript
const result = window.MormiCafeScenes.renderCafeScene(v, {
  seed: S.sessionId || "preview", pick: S.pick,
  input: S.out && S.out.input, ladder: S.out && S.out.ladder
});
box.innerHTML = result.html;
result.bind(box, {pick: id => { S.pick = id; renderView(v); }});
```

- [ ] **Step 6: 리믹스가 동일한 `view.kind` 분기로 자연스럽게 재사용되는지 테스트**

- [ ] **Step 7: 기존 분리 카드 CSS와 사용하지 않는 helper를 제거**

- [ ] **Step 8: 통합 테스트 통과 확인**

Run: `pytest tests/test_cafe.py -k "continuous or legacy_detached or remix" -v`

### Task 5: 전체 기능·시각 검증

**Files:**
- Modify: `tests/test_cafe.py` only if a verified regression needs a test
- Create: `tmp/cafe-scenes-preview.png`

**Interfaces:**
- Consumes: 완성된 정적 앱과 기존 카페 API
- Produces: 모바일 장면 검증 결과

- [ ] **Step 1: 전체 pytest 실행**

Run: `pytest -q`  
Expected: 모든 테스트 PASS

- [ ] **Step 2: 자산 용량·크기 검사**

Run: `pytest tests/test_cafe.py -k "asset or mobile_sized" -v`

- [ ] **Step 3: localhost 정적 경로 확인**

`/cafe`, `/cafe/assets/cafe-scenes.js`, `/cafe/assets/cafe-scenes.css`, 네 배경이 모두 HTTP 200이어야 한다.

- [ ] **Step 4: 320×568, 375×812, 460×900에서 스테이지 2~5 확인**

- [ ] **Step 5: 여러 세션에서 상품·배치·가격이 달라지고 같은 세션 재렌더에서는 고정되는지 확인**

- [ ] **Step 6: 리믹스 완주 확인**

줄 → 메뉴 세기 → 선택 → 합산 → 계산대 → 완료 장면이 흰 점멸이나 분리 카드 없이 이어져야 한다.

- [ ] **Step 7: 최종 변경 목록과 검증 결과 정리**

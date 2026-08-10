# Cafe Queue Integrated Scene Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the separated cafe-background and queue-card UI with one perspective cafe scene containing dynamically composed customer characters.

**Architecture:** Keep the deterministic `view.kind === "lines"` API contract unchanged. Add a focused DOM scene module that maps 1–5 customers per side onto percentage-based perspective slots, using a deterministic seed so rerenders stay stable while new sessions vary. Retain SVG and CSS fallbacks, and test the pure layout functions independently from browser rendering.

**Tech Stack:** Static HTML/CSS/JavaScript, FastAPI static serving, transparent PNG assets, pytest source-contract tests, existing deterministic Python cafe engine.

## Global Constraints

- Scope is only cafe stage 1, `줄 서기`; do not redesign menu, payment, or remix screens.
- Keep the API payload `{kind:"lines", left:int, right:int, badges:0|"all"}` unchanged.
- Keep arithmetic and shorter-line judging in Python; JavaScript renders only.
- Support 320–460px mobile widths; design baseline is 375×812px.
- All interactive targets must be at least 48×48px.
- Never bake customer counts, numbers, or answers into the background image.
- Never use red X, failure shake, countdown, or score feedback.
- Respect `prefers-reduced-motion`.
- Preserve fallback rendering when PNG assets fail.

---

## File Map

- Create `cafe/queue-scene.js`: pure seeded character selection, perspective slot data, and DOM markup generation.
- Create `cafe/queue-scene.css`: integrated scene layout, overlays, hints, selection, responsive rules, and reduced motion.
- Create `cafe/assets/queue-customers/`: ten normalized transparent customer images.
- Create `cafe/assets/bg-queue.png`: perspective cafe counter background with empty queue floor.
- Modify `cafe/index.html`: load scene module/styles and route only `view.kind === "lines"` through the new renderer.
- Modify `mormi_engine/api.py`: serve `/cafe/queue-scene.js`, `/cafe/queue-scene.css`, and nested queue asset paths through the existing static mount (no API schema change).
- Modify `tests/test_cafe.py`: source-contract, asset, determinism, uniqueness, coordinate, hint, fallback, and responsive tests.
- Modify `scripts/gen_assets.py`: add queue background and ten customer prompts plus the existing resize/optimization path.

---

### Task 1: Pure Queue Scene Configuration and Seeded Selection

**Files:**
- Create: `mormi-engine/cafe/queue-scene.js`
- Test: `mormi-engine/tests/test_cafe.py`

**Interfaces:**
- Consumes: `left: number`, `right: number`, `seed: string`, existing `badges` value.
- Produces: `window.MormiQueueScene.getQueueLayout(side, count, seed)` returning `{side, people:[{asset, flip, x, y, width, number}]}`.
- Produces: `window.MormiQueueScene.renderQueueScene(view, state)` returning an HTML string.

- [ ] **Step 1: Write failing source-contract tests**

Add tests that load `cafe/queue-scene.js` and assert it exports the exact names `QUEUE_SLOTS`, `CUSTOMERS`, `hashSeed`, `getQueueLayout`, and `renderQueueScene`. Assert five left and five right slots exist, with monotonically increasing `y` and `width` values.

- [ ] **Step 2: Run the focused tests and verify failure**

Run: `python -m pytest tests/test_cafe.py -k queue_scene -q`

Expected: failure because `queue-scene.js` does not exist.

- [ ] **Step 3: Implement perspective slots and deterministic selection**

Use these initial slots, where x/y/width are percentages and the anchor is the character's bottom center:

```js
const QUEUE_SLOTS = {
  left: [
    {x:43,y:38,width:10}, {x:38,y:49,width:12}, {x:32,y:61,width:14},
    {x:25,y:75,width:17}, {x:17,y:91,width:20}
  ],
  right: [
    {x:57,y:38,width:10}, {x:63,y:49,width:12}, {x:69,y:61,width:14},
    {x:76,y:75,width:17}, {x:84,y:91,width:20}
  ]
};
const CUSTOMERS = Array.from({length:10}, (_,i) => `/cafe/assets/queue-customers/customer-${i+1}.png`);
```

Implement a small stable string hash and seeded PRNG. Clamp count to 0–5. Select without adjacent duplicates; use no asset more than twice in one scene; ensure the first left and first right assets differ. Add `flip` only as a visual variant and keep the same result for identical arguments.

- [ ] **Step 4: Run focused and full tests**

Run: `python -m pytest tests/test_cafe.py -k queue_scene -q`

Expected: pass.

Run: `python -m pytest tests/ -q`

Expected: all existing tests pass.

---

### Task 2: Integrated Scene Markup, Hint States, and Touch Zones

**Files:**
- Modify: `mormi-engine/cafe/queue-scene.js`
- Create: `mormi-engine/cafe/queue-scene.css`
- Modify: `mormi-engine/cafe/index.html`
- Test: `mormi-engine/tests/test_cafe.py`

**Interfaces:**
- Consumes state `{seed, activeQueue, selectedQueue, hintAnimation, selectable}`.
- Produces markup with `.queue-scene`, `.queue-person`, `.queue-hitbox[data-queue]`, `.queue-label`, and optional `.queue-number`.
- `hintAnimation` is one of `idle`, `counting`, `badges`.

- [ ] **Step 1: Write failing integration contract tests**

Assert `index.html` loads `/cafe/assets/queue-scene.css` and `/cafe/assets/queue-scene.js`. Assert the old `.floor`, `.queues`, and `.queue` card markup is no longer generated for `v.kind === "lines"`. Assert the new JS contains both hitboxes and does not include literal answer counts outside hint badges.

- [ ] **Step 2: Run tests and verify failure**

Run: `python -m pytest tests/test_cafe.py -k 'integrated_queue or queue_touch or queue_hint' -q`

Expected: failure because the old separated renderer is still active.

- [ ] **Step 3: Implement scene markup**

Render one aspect-ratio container with `bg-queue.png` as its full background. Place customers absolutely with `left`, `top`, and `width` from layout slots; use `transform: translate(-50%,-100%)` so the coordinate anchors at the feet. Render left and right invisible hitboxes spanning each perspective path. Place compact labels near the lower corners.

When `badges === "all"`, set `hintAnimation:"badges"` and show number badges. For ladder 1, use `hintAnimation:"counting"` without numbers. During the shorter-line choice beat, set `selectable:true`; otherwise hitboxes use `pointer-events:none`.

- [ ] **Step 4: Implement styles and accessibility**

Set a single rounded scene boundary, no internal card backgrounds. Use `aria-label` on queue paths, decorative empty `alt` for character PNGs, and `aria-hidden` on badges that duplicate visible information. Give hitboxes minimum 48px effective width. Use outline plus light mint floor glow for active/selected state, not color alone.

Add responsive rules for 320px, 375px, and 460px widths. Add `@media (prefers-reduced-motion: reduce)` to disable bob/count transitions and use opacity changes.

- [ ] **Step 5: Connect current input and result states**

Derive `activeQueue` from the currently selected two-number input slot. Keep it stable when rerendering. During queue-choice input, clicking a scene hitbox submits the same existing values (`왼쪽 줄` or `오른쪽 줄`) as the buttons, so engine behavior remains unchanged. Keep explicit bottom buttons as an accessible alternative if needed, but visually subordinate them.

- [ ] **Step 6: Run full tests**

Run: `python -m pytest tests/ -q`

Expected: all tests pass.

---

### Task 3: Queue Background and Ten Customer Assets

**Files:**
- Modify: `mormi-engine/scripts/gen_assets.py`
- Create: `mormi-engine/cafe/assets/bg-queue.png`
- Create: `mormi-engine/cafe/assets/queue-customers/customer-1.png` through `customer-10.png`
- Test: `mormi-engine/tests/test_cafe.py`

**Interfaces:**
- Consumes the existing `OPENAI_API_KEY` and optimization pipeline.
- Produces one optimized queue background and ten normalized RGBA customer images.

- [ ] **Step 1: Write failing asset tests**

Assert the background and all ten customer assets exist. Use Pillow to assert every customer is RGBA, has transparent corners, is at most 384×512px, and is below 300KB. Assert the background is at most 1024px wide and below 700KB.

- [ ] **Step 2: Run asset tests and verify failure**

Run: `python -m pytest tests/test_cafe.py -k queue_assets -q`

Expected: failure listing missing queue assets.

- [ ] **Step 3: Add exact generation prompts**

Add `bg-queue` using the prompt in the approved design spec. Add ten character prompts that share this invariant:

```text
Full-body cafe customer seen from a rear three-quarter view, facing away toward a counter. Soft pastel 2D storybook illustration, thick rounded outline, neutral standing pose, feet aligned at the same baseline, transparent PNG, no shadow, no text, no number, no background, generous transparent margin, consistent camera angle.
```

Vary hair, outerwear, trousers/skirt, height, backpack/tote/hat, and palette. Avoid stereotyped labels in filenames or runtime data.

- [ ] **Step 4: Generate and optimize assets**

Run: `python scripts/gen_assets.py --only bg-queue customer-1 customer-2 customer-3 customer-4 customer-5 customer-6 customer-7 customer-8 customer-9 customer-10`

Run: `python scripts/gen_assets.py --optimize-only`

Expected: eleven files generated; total queue asset size remains appropriate for mobile.

- [ ] **Step 5: Visually inspect contact sheets**

Create a local contact sheet showing all ten customers at equal size and another showing 1–5 people on both queue paths. Verify consistent foot baseline, camera direction, no baked numbers/backgrounds, and no overlap.

- [ ] **Step 6: Run asset and full tests**

Run: `python -m pytest tests/test_cafe.py -k queue_assets -q`

Run: `python -m pytest tests/ -q`

Expected: all tests pass.

---

### Task 4: Browser Visual Verification and Coordinate Tuning

**Files:**
- Modify if required: `mormi-engine/cafe/queue-scene.js`
- Modify if required: `mormi-engine/cafe/queue-scene.css`
- Test: browser screenshots and existing test suite

**Interfaces:**
- Consumes the completed scene renderer and assets.
- Produces final tuned percentage coordinates with no API changes.

- [ ] **Step 1: Start the local mock server**

Run: `MORMI_MOCK=1 python -m uvicorn mormi_engine.api:app --port 8000`

Open: `http://localhost:8000/cafe`

- [ ] **Step 2: Capture baseline screenshots**

Capture the line-count screen at 320×568, 375×812, and 460×900 for counts 1/5, 3/4, and 5/1. Capture hint badges and shorter-line selection states.

- [ ] **Step 3: Tune only coordinate constants and scene CSS**

Adjust `QUEUE_SLOTS`, background positioning, customer width, hitbox polygons, and label positions until:

- feet contact the floor;
- customers face the counter;
- near customers are larger than far customers;
- neither queue covers the employee or counter;
- no characters overlap or clip;
- the scene is immediately recognizable as two cafe queues.

- [ ] **Step 4: Verify interaction behavior**

Check number-slot highlighting, counting animation, number badges, left/right touch selection, wrong-answer gentle return, and aha highlight. Verify the customer set does not reshuffle during any state change.

- [ ] **Step 5: Run final automated verification**

Run: `python -m pytest tests/ -q`

Run: `MORMI_MOCK=1 MORMI_DATA_DIR=<temporary-directory> python scripts/playthrough.py`

Expected: all tests pass and all five stages still complete, proving the queue UI did not alter engine progression.

---

## Self-Review Result

- Spec coverage: background composition, 10 customers, perspective slots, deterministic variety, hints, choice state, accessibility, fallbacks, responsive behavior, and visual QA each map to a task.
- Placeholder scan: no TBD, TODO, or unspecified implementation steps remain.
- Type consistency: `seed`, `activeQueue`, `selectedQueue`, `hintAnimation`, `getQueueLayout`, and `renderQueueScene` use the same names throughout.
- Scope check: only stage 1 changes; menu and payment screens remain untouched.


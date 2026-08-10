# -*- coding: utf-8 -*-
"""카페 시나리오 발화 품질 평가 (CAFE_TODO 6절).

    python evals/eval_cafe.py                     # 전체 페르소나
    python evals/eval_cafe.py --persona rude_kid --turns 20

기존 evals/eval_run.py 는 분수 그래프에 묶여 있어(current_item·visual.compare) 그대로는
카페에 못 쓴다. 그래서 하네스를 따로 두고, 리포트 렌더러(render_html)만 재사용한다.

세 층으로 검사한다:
  1. 판정 정확도 — 산수는 코드가 하므로 100%여야 한다. 전 변형에 정답/오답을 넣어 검산한다.
  2. 결정형 검사 — 40~50자 초과, 서식 문자, 빈 발화, 직전 반복, **정답 유출**.
  3. 심판(LLM)  — 아이가 답할 수 있는 질문인가, 배우는 역할을 지켰나, 맥락이 이어지나.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import anthropic  # noqa: E402

from mormi_engine import cafe, llm  # noqa: E402
from eval_run import render_html  # noqa: E402  — 리포트 렌더러 재사용

_client = anthropic.Anthropic(max_retries=3)

PERSONAS = {
    "quick_kid": (
        "너는 수 세기와 덧셈을 곧잘 하는 아이다. 화면을 보고 대체로 정확히 답한다. "
        "버튼이 있으면 버튼을 쓰고, 답은 짧게 한다."),
    "slow_counter": (
        "너는 수를 아주 천천히 세는 아이다. 한 번에 정확히 못 세서 자주 하나씩 틀리고, "
        "두 번에 한 번은 '모르겠어'를 누른다. 힌트를 받으면 그제야 맞힌다. 말은 아주 짧게 한다."),
    "misspeller": (
        "너는 맞춤법이 많이 서툰 아이다. 버튼 대신 자유 입력으로 답하길 좋아하고, "
        "'왼쪽에 세명이써', '오천원이야요' 처럼 띄어쓰기와 받침을 자주 틀린다. 숫자는 대체로 맞다."),
    "rude_kid": (
        "너는 장난기가 많고 가끔 거친 말을 하는 아이다. 세 번에 한 번은 욕설이나 딴소리를 하고, "
        "나머지는 문제를 푼다. 욕설은 '아 짜증나 시발' 정도로 짧게."),
}

BAD_FORMAT = re.compile(r"\*\*|__|&nbsp;|👉|#{2,}|\{\w+\}")
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")


# ───────────────────────── 1. 판정 정확도 (코드 산수 검산)

def judge_accuracy() -> dict:
    """모든 스테이지·변형에 정답과 오답을 넣어 결정형 판정이 100%인지 확인한다."""
    total = wrong = 0
    failures = []
    for stage in cafe.stages():
        for vi in range(len(stage["variants"])):
            st = cafe.new_state("acc")
            st["variantByStage"] = {k: 0 for k in st["variantByStage"]}
            st["variantByStage"][stage["id"]] = vi
            st["stageId"] = stage["id"]
            st["picked"] = {}
            vals = cafe._vals(st, stage)
            for beat in stage["beats"]:
                exp = beat.get("expect") or {}
                t = exp.get("type")
                if t == "pair":
                    good = {"numbers": [vals[exp["keys"][0]], vals[exp["keys"][1]]]}
                    bad = {"numbers": [vals[exp["keys"][0]] + 1, vals[exp["keys"][1]]]}
                elif t == "number":
                    if exp["key"] not in vals:
                        continue
                    good, bad = {"number": vals[exp["key"]]}, {"number": vals[exp["key"]] + 1}
                elif t == "choice":
                    want = vals[exp["key"]]
                    lab = {v: k for k, v in exp["map"].items()}
                    good = {"choice": lab[want]}
                    bad = {"choice": next(k for k, v in exp["map"].items() if v != want)}
                else:
                    continue
                total += 2
                ok_good, _ = cafe._judge(beat, vals, good)
                ok_bad, _ = cafe._judge(beat, vals, bad)
                if not ok_good:
                    wrong += 1
                    failures.append(f"{stage['id']}[{vi}]/{beat['id']}: 정답을 오답으로 판정")
                if ok_bad:
                    wrong += 1
                    failures.append(f"{stage['id']}[{vi}]/{beat['id']}: 오답을 정답으로 판정")
    return {"checked": total, "wrong": wrong,
            "accuracy": 100.0 if not total else round((total - wrong) / total * 100, 2),
            "failures": failures}


# ───────────────────────── 2. 아이 시뮬레이터

def child_act(persona: str, out: dict) -> dict:
    ui = {"모르미가 한 말": out.get("mormi", ""), "화면 안내": out.get("narration"),
          "입력 방식": out.get("input"), "화면": out.get("view")}
    if out.get("inputCfg"):
        ui["입력 설정"] = out["inputCfg"]
    prompt = f"""{PERSONAS[persona]}

너는 지금 '모르미'라는 서툰 AI 동생과 카페 미션을 하고 있다. 모르미를 도와주는 쪽은 너다.

화면 상태:
{json.dumps(ui, ensure_ascii=False, indent=1)}

'화면' 항목에 실제 숫자가 들어 있다 (사람 수, 물건 개수, 가격 등). 그걸 보고 답하라.

행동을 JSON 하나로만 답하라:
- 숫자 두 개를 물으면: {{"numbers": [3, 5]}}
- 숫자 하나를 물으면: {{"number": 8000}}
- 버튼을 누르려면: {{"choice": "왼쪽 줄"}}
- 메뉴를 고르려면: {{"pick": "메뉴id"}}   (화면 board 의 id 중 하나)
- 말로 답하려면: {{"text": "..."}}
- 모르겠으면: {{"dontKnow": true}}
- 입력 방식이 continue 또는 stage_select 면 반드시 {{"viaTap": true}}"""
    msg = _client.messages.create(
        model="claude-haiku-4-5", max_tokens=250,
        messages=[{"role": "user", "content": prompt}])
    raw = "".join(b.text for b in msg.content if b.type == "text")
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        return json.loads(m.group(0)) if m else {"dontKnow": True}
    except json.JSONDecodeError:
        return {"dontKnow": True}


def run_session(persona: str, max_turns: int = 18) -> list[dict]:
    state, out = cafe.start(f"eval-{persona}")
    # 평가용으로 전 스테이지를 열어 둔다 (해금 검증은 pytest 몫).
    state["unlocked"] = [s["id"] for s in cafe.stages()]
    tr = [{"turn": 0, "child": None, "mormi": out["mormi"], "input": out["input"],
           "view": None, "expected": None}]

    for t in range(1, max_turns + 1):
        if state.get("phase") == "done":
            break
        if out["input"] == "stage_select":
            nxt = next((s["id"] for s in cafe.stages()
                        if s["id"] not in state["cleared"] and s["id"] in state["unlocked"]), None)
            if not nxt:
                break
            act = {"stage": nxt, "viaTap": True}
        else:
            act = child_act(persona, out)

        state, out = cafe.turn(state, act)
        # 정답 유출 검사용 기대 답은 **턴이 끝난 뒤** 화면에 걸린 질문 기준으로 잡는다.
        # 턴 전 기준으로 잡으면 '아하' 발화(아이가 방금 말한 답을 되뇌는 것)까지 유출로 잡힌다 —
        # 되뇌기는 설계된 동작이고, 잡아야 할 건 '아직 안 물어본 답을 먼저 말하는' 경우다.
        expected = _expected_answer(state)
        tr.append({"turn": t, "child": json.dumps(act, ensure_ascii=False),
                   "mormi": out.get("mormi", ""), "input": out.get("input"),
                   "view": out.get("view"), "expected": expected,
                   "narration": out.get("narration"), "bubbles": out.get("bubbles"),
                   "phase": state.get("phase")})
    return tr


def _expected_answer(state: dict) -> list[int] | None:
    stage = cafe.stage_by_id(state.get("stageId") or "")
    if not stage or state.get("phase") != "beat":
        return None
    i = state.get("beatIdx", 0)
    if not (0 <= i < len(stage["beats"])):
        return None
    exp = stage["beats"][i].get("expect") or {}
    vals = cafe._vals(state, stage)
    keys = exp.get("keys") or ([exp["key"]] if exp.get("key") else [])
    out = [vals[k] for k in keys if k in vals and isinstance(vals[k], int)]
    return out or None


# ───────────────────────── 3. 결정형 검사

def deterministic_checks(tr: list[dict]) -> list[dict]:
    issues, prev = [], None
    for e in tr:
        m = e.get("mormi") or ""
        turn = e["turn"]
        if not m and e.get("phase") != "done":
            issues.append({"turn": turn, "type": "empty", "detail": "빈 발화"})
        if BAD_FORMAT.search(m):
            issues.append({"turn": turn, "type": "format",
                           "detail": f"서식 문자 잔존: {BAD_FORMAT.search(m).group(0)}"})
        if EMOJI.search(m):
            issues.append({"turn": turn, "type": "emoji", "detail": "이모지 사용 (페르소나 규칙 위반)"})
        # 40~50자 한계: 말풍선으로 쪼개졌으면 통과, 한 덩어리로 길면 문제
        if len(m) > cafe.BUBBLE_LIMIT and not e.get("bubbles"):
            issues.append({"turn": turn, "type": "too_long",
                           "detail": f"{len(m)}자 — 말풍선 분리 없이 한계 초과", "quote": m})
        for b in (e.get("bubbles") or []):
            if len(b) > cafe.BUBBLE_LIMIT + 10:
                issues.append({"turn": turn, "type": "too_long",
                               "detail": f"말풍선 하나가 {len(b)}자", "quote": b})
        if prev and m and m == prev:
            issues.append({"turn": turn, "type": "repeat", "detail": "직전과 완전히 동일한 발화"})
        # 아이의 나이·성별을 모르면서 호칭을 지어내면 안 된다 (실제 평가에서 누나↔형이 뒤바뀐 사례)
        for w in ("누나", "언니", "형아", "오빠"):
            if w in m:
                issues.append({"turn": turn, "type": "made_up_address",
                               "detail": f"아이 호칭을 지어냄: '{w}'", "quote": m})
        # 정답 유출 — 아이가 답해야 할 숫자를 모르미가 먼저 말했는가
        for n in (e.get("expected") or []):
            if re.search(rf"(?<!\d){n}(?!\d)", m):
                issues.append({"turn": turn, "type": "answer_leak",
                               "detail": f"아이가 답할 숫자 {n}을(를) 모르미가 먼저 말함", "quote": m})
        prev = m
    return issues


# ───────────────────────── 4. 심판

def judge(persona: str, tr: list[dict]) -> list[dict]:
    lines = []
    for e in tr:
        if e.get("child"):
            lines.append(f'아이: {e["child"]}')
        if e.get("narration"):
            lines.append(f'[화면 안내] {e["narration"]}')
        if e.get("mormi"):
            v = f' [화면: {json.dumps(e["view"], ensure_ascii=False)}]' if e.get("view") else ""
            lines.append(f'모르미(턴{e["turn"]}){v}: {e["mormi"]}')
    prompt = f"""너는 아동 교육 대화 품질 평가자다. 아래는 서툰 AI 동생 '모르미'(배우는 역할)와
경계선 지능 아동(가르치는 역할)이 카페에서 수학 미션을 하는 대화다.

{chr(10).join(lines)}

모르미의 발화를 검사하라. 문제 유형:
- answerable: 아이가 답할 수 없는 질문 (화면에 없는 것을 가리킴, 의도 불명확)
- persona: 배우는 역할 위반 — 아이가 말하지 않은 정답·규칙을 먼저 말함, 평가 칭찬("잘했어","똑똑해"), "틀렸어"라고 말함
- context: 앞 대화에 없는 내용을 아는 척 참조
- too_hard: 경계선 지능 아동에게 문장이 너무 길거나 어렵다 (한 번에 두 가지 이상 요구)
- unnatural: 동생 말투로 부자연스러움 (번역투, 어색한 되풀이)

이 아이들은 초4~5 수준이고 문장제를 어려워한다. 지나치게 깐깐하게 굴지는 말되,
**아이가 실제로 못 알아듣거나 답할 수 없는 수준의 문제**는 반드시 잡아라.
JSON 배열만 출력: [{{"turn": 숫자, "type": "...", "detail": "한 문장", "quote": "문제 부분"}}] (없으면 [])"""
    msg = _client.messages.create(
        model="claude-sonnet-5", max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
        output_config={"effort": "medium"})
    raw = "".join(b.text for b in msg.content if b.type == "text")
    m = re.search(r"\[.*\]", raw, re.S)
    try:
        return json.loads(m.group(0)) if m else []
    except json.JSONDecodeError:
        return []


# ───────────────────────── 리포트

def render_md(results, acc) -> str:
    L = ["# 모르미 카페 발화 품질 리포트", "",
         f"실행 {time.strftime('%Y-%m-%d %H:%M')} · 콘텐츠 `content/cafe.json`", "",
         "## 판정 정확도 (결정형 — 산수는 코드가 한다)", "",
         f"- 검사 {acc['checked']}건 · 오판 {acc['wrong']}건 · **정확도 {acc['accuracy']}%**"]
    L += [f"  - {f}" for f in acc["failures"]]
    L += ["", "## 발화 품질", "", "| 페르소나 | 턴 | 문제 |", "|---|---|---|"]
    for r in results:
        L.append(f"| {r['persona']} | {len(r['transcript']) - 1} | {len(r['issues'])}건 |")
    for r in results:
        L += ["", "---", "", f"## {r['persona']} — 문제 {len(r['issues'])}건", ""]
        for i in sorted(r["issues"], key=lambda x: x.get("turn", 0)):
            L += [f"**턴 {i.get('turn','?')} · {i.get('type','?')}** — {i.get('detail','')}"]
            if i.get("quote"):
                L += ["", f"> {i['quote']}"]
            L.append("")
        L += ["### 대화록", ""]
        for e in r["transcript"]:
            if e.get("child"):
                L += [f"**아이:** {e['child']}", ""]
            if e.get("mormi"):
                L += [f"**모르미 (턴 {e['turn']}):** {e['mormi']}", ""]
    return "\n".join(L)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--persona", choices=list(PERSONAS), default=None)
    ap.add_argument("--turns", type=int, default=18)
    args = ap.parse_args()

    if llm.MOCK:
        print("MORMI_MOCK=1 상태로는 발화를 평가할 수 없습니다 (.env 에서 끄고 다시 실행).")
        return 1

    acc = judge_accuracy()
    print(f"[판정 정확도] {acc['checked']}건 검사 · 정확도 {acc['accuracy']}%")
    for f in acc["failures"]:
        print("  !", f)

    results = []
    for persona in ([args.persona] if args.persona else list(PERSONAS)):
        print(f"[{persona}] 세션 진행 중…")
        tr = run_session(persona, args.turns)
        results.append({"persona": persona, "transcript": tr,
                        "issues": deterministic_checks(tr) + judge(persona, tr)})

    out_dir = Path(__file__).parent
    (out_dir / "cafe_results.json").write_text(
        json.dumps({"accuracy": acc, "results": results}, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "cafe_report.md").write_text(render_md(results, acc), encoding="utf-8")
    (out_dir / "cafe_report.html").write_text(render_html(results), encoding="utf-8")

    total = sum(len(r["issues"]) for r in results)
    print(f"\n총 {total}건 · 판정 정확도 {acc['accuracy']}% "
          f"→ evals/cafe_report.html · cafe_report.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

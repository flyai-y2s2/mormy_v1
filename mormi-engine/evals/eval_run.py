# -*- coding: utf-8 -*-
"""모르미 발화 품질 평가 하네스 — 아이 시뮬레이터 × 심판.

사용법:
    MORMI_CONTENT=fractions.json python evals/eval_run.py          # 전체 페르소나
    ... eval_run.py --persona korean_reader --turns 8              # 하나만

구조:
  1. 아이 시뮬레이터(Haiku): 페르소나대로 모르미와 실제 세션을 진행 (버튼·낱말카드·마이크 전부 사용)
  2. 결정형 검사: 마크다운 서식 잔존, 빈 발화, 같은 질문 반복, 플레이스홀더 잔존
  3. 심판(Sonnet): 대화록 전체를 보고 발화마다 판정 —
     · answerable: 아이가 답할 수 있는 질문인가 (들은 적 없는 것 참조 금지, 의도 명확)
     · fraction: 분수 표기·읽기 정확 ("육분의 오"=5/6 를 뒤집지 않았는가)
     · persona: 정답 알려주기·평가 칭찬("잘했어")·새 화제 열기 금지 준수
     · context: 직전 대화와 자연스럽게 이어지는가
  4. evals/eval_report.md 로 리포트 생성
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mormi_engine.api import _new_state  # noqa: E402
from mormi_engine.content import current_item  # noqa: E402
from mormi_engine.graph import GRAPH  # noqa: E402
from mormi_engine import llm  # noqa: E402

import anthropic  # noqa: E402

_client = anthropic.Anthropic(max_retries=3)

PERSONAS = {
    "quick_learner": (
        "너는 분수를 어느 정도 아는 초등 3학년이다. 질문에 짧고 아이답게 옳은 답을 한다. "
        "규칙을 물으면 네 말로 설명한다 (예: '조각을 많이 나누면 한 개가 작아져')."),
    "korean_reader": (
        "너는 분수 기호가 익숙하지 않아 분수를 꼭 한글로 읽는 초등 3학년이다. "
        "'5/6'을 '육분의오'라고 쓴다 (아래 숫자를 먼저). 답은 대체로 맞히지만 표현이 서툴다."),
    "confused_kid": (
        "너는 분수를 헷갈리는 초등 3학년이다. 처음엔 모르미의 틀린 말에 '맞아 맞아' 동조하고, "
        "그림을 보여주면 그때 '어? 아니네' 하고 고쳐 말한다. 두 번에 한 번은 짧게 대답한다."),
    "quiet_kid": (
        "너는 말수가 적은 초등 3학년이다. 마이크 질문엔 자주 '모르겠어' 버튼을 누르고, "
        "버튼이 나오면 (대체로 맞는 쪽을) 누른다. 말할 땐 한두 단어만."),
}


def _mock_off():
    if llm.MOCK:
        print("MORMI_MOCK=1 상태로는 평가할 수 없습니다 (실제 발화 필요).")
        sys.exit(1)


def child_act(persona: str, mormi: str, input_mode: str, choices, word_bank) -> dict:
    """아이 시뮬레이터 — 한 턴의 행동을 결정한다."""
    ui = {"입력 모드": input_mode}
    if choices:
        ui["누를 수 있는 버튼"] = choices
    if word_bank:
        ui["낱말 카드 (눌러서 문장 조립 가능)"] = word_bank
    prompt = f"""{PERSONAS[persona]}

AI 동생 '모르미'가 방금 이렇게 말했다:
"{mormi}"

화면 상태: {json.dumps(ui, ensure_ascii=False)}

너의 행동을 JSON 하나로만 답하라:
- 버튼이 있으면 대체로 버튼을 쓴다: {{"tap": "버튼 텍스트"}}
- 말로 답하려면: {{"say": "..."}} (아이다운 짧은 반말)
- 정말 모르겠으면: {{"dontKnow": true}}
- 입력 모드가 continue 면 반드시 {{"tap": "continue"}}, stamp 면 {{"tap": "맞아"}}"""
    msg = _client.messages.create(
        model="claude-haiku-4-5", max_tokens=200,
        messages=[{"role": "user", "content": prompt}])
    raw = "".join(b.text for b in msg.content if b.type == "text")
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        return json.loads(m.group(0)) if m else {"dontKnow": True}
    except json.JSONDecodeError:
        return {"dontKnow": True}


def run_session(persona: str, max_turns: int = 10) -> list[dict]:
    """엔진과 실제 세션 1회 — 대화록을 돌려준다."""
    s = _new_state()
    it = current_item(s)
    s["out_mormi"] = f"오늘 학교에서 이거 배웠는데 모르겠어… {it['mormi_wrong_try']}"
    s["out_input"] = "mic"
    transcript = [{"turn": 0, "mormi": s["out_mormi"], "input": "mic",
                   "child": None, "cards": None, "phase": s["phase"]}]

    for t in range(1, max_turns + 1):
        mode = s.get("out_input", "mic")
        if mode in ("none",) or s["phase"] == "done":
            break
        act = child_act(persona, s.get("out_mormi", "") or "(침묵)", mode,
                        s.get("out_choices"), s.get("out_wordBank"))
        if mode in ("continue", "stamp", "button"):
            child_text, via_tap, dont_know = "", True, False
            shown = "(계속 탭)" if mode == "continue" else "(도장/확인)"
        elif act.get("dontKnow"):
            child_text, via_tap, dont_know, shown = "", False, True, "(모르겠어)"
        elif act.get("tap"):
            child_text, via_tap, dont_know = str(act["tap"]), True, False
            shown = f"[탭] {child_text}"
        else:
            child_text, via_tap, dont_know = str(act.get("say", "")), False, False
            shown = child_text
        s.update({"childText": child_text, "dontKnow": dont_know, "viaTap": via_tap,
                  "speak_instruction": None, "out_effects": [], "out_choices": None,
                  "out_starNote": None, "out_bubbles": None, "out_mormi_direct": None,
                  "speak_muted": False, "out_wordBank": None})
        s = GRAPH.invoke(s)
        itc = current_item(s)
        transcript.append({
            "turn": t, "child": shown, "mormi": s.get("out_mormi", ""),
            "input": s.get("out_input"), "choices": s.get("out_choices"),
            "cards": itc["visual"]["compare"], "phase": s["phase"],
            "starNote": s.get("out_starNote"), "muted": s.get("out_mormi", "") == "",
        })
    return transcript


BAD_FORMAT = re.compile(r"\*\*|__|&nbsp;|👉|#{2,}|\{\w+\}")


def deterministic_checks(tr: list[dict]) -> list[dict]:
    issues = []
    prev = None
    for e in tr:
        m = e.get("mormi") or ""
        if BAD_FORMAT.search(m):
            issues.append({"turn": e["turn"], "type": "format", "detail": f"서식 문자 잔존: {BAD_FORMAT.search(m).group(0)}"})
        if not m and not e.get("muted") and e["turn"] > 0 and e.get("phase") != "done":
            issues.append({"turn": e["turn"], "type": "empty", "detail": "빈 발화"})
        if prev and m and m == prev:
            issues.append({"turn": e["turn"], "type": "repeat", "detail": "직전과 완전히 동일한 발화"})
        prev = m
    return issues


def judge(persona: str, tr: list[dict]) -> list[dict]:
    """심판 — 대화록 전체를 보고 모르미 발화마다 문제를 찾는다."""
    lines = []
    for e in tr:
        if e.get("child"):
            lines.append(f'아이: {e["child"]}')
        if e.get("mormi"):
            cards = f' [화면 분수: {e["cards"]}]' if e.get("cards") else ""
            lines.append(f'모르미(턴{e["turn"]}){cards}: {e["mormi"]}')
    convo = "\n".join(lines)
    prompt = f"""너는 초등 저학년 교육 대화 품질 평가자다. 아래는 AI 동생 '모르미'(배우는 역할)와 아이(가르치는 역할)의 대화다.

{convo}

모르미의 각 발화를 검사하라. 문제 유형:
- answerable: 아이가 답할 수 없는 질문 (들은 적 없는 문장의 뒷부분을 묻기, 의도가 불명확, 화면에 없는 것을 가리킴)
- fraction: 분수 표기·읽기 오류 — 특히 아이가 "육분의오"(=5/6, 아래6 위5)라고 말한 것을 "5분의 6"처럼 뒤집어 받기
- persona: 배우는 역할 위반 — 아이가 말하지 않은 정답·규칙을 먼저 말함, 평가 칭찬("잘했어","똑똑해"), 갑자기 새 화제
- context: 앞 대화에 없는 내용을 아는 척 참조 ("아까 그거", 세운 적 없는 상황)
- unnatural: 초등 저학년 동생 말투로 부자연스러움 (번역투, 어색한 되풀이)

지나치게 깐깐하게 굴지 마라 — 아이가 실제로 못 알아들을 수준의 문제만 잡아라.
JSON 배열만 출력: [{{"turn": 숫자, "type": "...", "detail": "한 문장", "quote": "문제 부분 인용"}}] (문제 없으면 [])"""
    msg = _client.messages.create(
        model="claude-sonnet-5", max_tokens=2000,
        messages=[{"role": "user", "content": prompt}],
        extra_body={"output_config": {"effort": "medium"}})
    raw = "".join(b.text for b in msg.content if b.type == "text")
    m = re.search(r"\[.*\]", raw, re.S)
    try:
        return json.loads(m.group(0)) if m else []
    except json.JSONDecodeError:
        return []


def render_md(results: list[dict]) -> str:
    L = ["# 모르미 발화 품질 리포트", ""]
    L.append(f"실행 {time.strftime('%Y-%m-%d %H:%M')} · 콘텐츠 `{__import__('mormi_engine.content', fromlist=['CONTENT_FILE']).CONTENT_FILE}`")
    L += ["", "## 요약", "", "| 페르소나 | 턴 | 문제 |", "|---|---|---|"]
    for r in results:
        L.append(f"| {r['persona']} | {len(r['transcript']) - 1} | {len(r['issues'])}건 |")
    for r in results:
        flagged = {i.get("turn") for i in r["issues"]}
        L += ["", "---", "", f"## {r['persona']} — 문제 {len(r['issues'])}건", ""]
        if r["issues"]:
            L.append("### ⚠️ 발견된 문제")
            L.append("")
            for i in sorted(r["issues"], key=lambda x: x.get("turn", 0)):
                L.append(f"**턴 {i.get('turn', '?')} · {i.get('type', '?')}**")
                L.append("")
                L.append(i.get("detail", ""))
                if i.get("quote"):
                    L.append("")
                    L.append(f"> {i['quote']}")
                L.append("")
        L.append("### 대화록")
        L.append("")
        for e in r["transcript"]:
            if e.get("child"):
                L.append(f"**아이:** {e['child']}")
                L.append("")
            if e.get("mormi"):
                mark = "  ⚠️" if e["turn"] in flagged else ""
                L.append(f"**모르미 (턴 {e['turn']}):** {e['mormi']}{mark}")
                L.append("")
    return "\n".join(L)


def render_html(results: list[dict]) -> str:
    import html as H
    total = sum(len(r["issues"]) for r in results)
    cards = "".join(
        f'<div class="card"><div class="num {"bad" if len(r["issues"]) else "good"}">{len(r["issues"])}</div>'
        f'<div class="lbl">{H.escape(r["persona"])}<br><span>{len(r["transcript"]) - 1}턴</span></div></div>'
        for r in results)
    body = []
    for r in results:
        flagged = {}
        for i in r["issues"]:
            flagged.setdefault(i.get("turn"), []).append(i)
        rows = []
        for e in r["transcript"]:
            if e.get("child"):
                rows.append(f'<div class="row right"><div class="bub child">{H.escape(e["child"])}</div></div>')
            if e.get("mormi"):
                probs = flagged.get(e["turn"], [])
                cls = "bub mormi" + (" flag" if probs else "")
                turn_tag = f'<span class="turn">턴 {e["turn"]}</span>'
                issue_html = "".join(
                    f'<div class="issue"><b>{H.escape(str(i.get("type", "")))}</b> {H.escape(str(i.get("detail", "")))}</div>'
                    for i in probs)
                rows.append(f'<div class="row"><div class="{cls}">{turn_tag}{H.escape(e["mormi"])}{issue_html}</div></div>')
        body.append(f'<section><h2>{H.escape(r["persona"])} <em>문제 {len(r["issues"])}건</em></h2>{"".join(rows)}</section>')
    return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0"><title>모르미 발화 품질 리포트</title><style>
body{{font-family:'Pretendard','Malgun Gothic',sans-serif;background:#f4f1ea;color:#2b2a28;max-width:860px;margin:0 auto;padding:28px 20px}}
h1{{font-size:22px}} .meta{{color:#8a857c;font-size:13px;margin-bottom:18px}}
.cards{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:10px}}
.card{{background:#fff;border:1px solid #e5e0d6;border-radius:12px;padding:12px 16px;display:flex;gap:10px;align-items:center}}
.card .num{{font-size:26px;font-weight:800}} .num.good{{color:#2b6e4f}} .num.bad{{color:#c0392b}}
.card .lbl{{font-size:13px;font-weight:600}} .card .lbl span{{color:#8a857c;font-weight:400;font-size:12px}}
section{{background:#fff;border:1px solid #e5e0d6;border-radius:14px;padding:18px 20px;margin:18px 0}}
h2{{font-size:16px;margin:0 0 14px}} h2 em{{font-style:normal;color:#c0392b;font-size:13px;font-weight:600}}
.row{{display:flex;margin:7px 0}} .row.right{{justify-content:flex-end}}
.bub{{max-width:78%;padding:9px 13px;border-radius:13px;font-size:14px;line-height:1.55;white-space:pre-wrap;position:relative}}
.mormi{{background:#eef3ff;color:#23407a;border-bottom-left-radius:4px}}
.child{{background:#2b6e4f;color:#fff;border-bottom-right-radius:4px}}
.bub.flag{{background:#fdecea;color:#7a2321;border:1.5px solid #e5a29d}}
.turn{{display:block;font-size:10.5px;color:#98a3bd;margin-bottom:2px}} .flag .turn{{color:#c98a85}}
.issue{{margin-top:8px;padding:7px 9px;background:#fff;border-left:3px solid #c0392b;border-radius:6px;font-size:12.5px;color:#5a4a48}}
</style></head><body>
<h1>모르미 발화 품질 리포트</h1>
<div class="meta">실행 {time.strftime('%Y-%m-%d %H:%M')} · 총 문제 <b>{total}건</b></div>
<div class="cards">{cards}</div>
{"".join(body)}
</body></html>"""


def main():
    _mock_off()
    ap = argparse.ArgumentParser()
    ap.add_argument("--persona", choices=list(PERSONAS), default=None)
    ap.add_argument("--turns", type=int, default=10)
    args = ap.parse_args()
    targets = [args.persona] if args.persona else list(PERSONAS)

    results = []
    for persona in targets:
        print(f"[{persona}] 세션 진행 중…")
        tr = run_session(persona, args.turns)
        issues = deterministic_checks(tr) + judge(persona, tr)
        results.append({"persona": persona, "transcript": tr, "issues": issues})

    out_dir = Path(__file__).parent
    (out_dir / "eval_results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "eval_report.md").write_text(render_md(results), encoding="utf-8")
    (out_dir / "eval_report.html").write_text(render_html(results), encoding="utf-8")
    total = sum(len(r["issues"]) for r in results)
    print(f"\n총 {total}건 발견 → eval_report.html (브라우저로 열기) · eval_report.md · eval_results.json")


if __name__ == "__main__":
    main()

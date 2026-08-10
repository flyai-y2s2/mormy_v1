# -*- coding: utf-8 -*-
"""카페 시나리오 엔진 — 비트 상태머신.

설계 원칙은 기존 graph.py 와 같다: **판단·전이는 코드, 발화는 LLM.**
  · 이 파일 안에 모르미의 완성 대사는 하나도 없다. 상태머신은 speak_instruction(지시문)만
    만들고, 실제 문장은 speak() 안의 LLM 이 매번 새로 생성한다.
  · 산수 판정은 전부 결정형이다 (_judge). LLM 은 산수에 절대 관여하지 않는다.
  · 유일한 예외 두 곳: (1) 안전망 분류 보조, (2) 발화 생성.

턴 흐름:
    gate(안전망) → route(맵/도입/비트/마무리) → judge(결정형) → 전이 → 지시문 → speak(LLM)
"""
import json
import random
import re
import time
import uuid
from pathlib import Path

from . import llm
from .content import _fill  # variants 치환기 재사용 ({key} 치환 + 타입 보존)

CONTENT_PATH = Path(__file__).parent.parent / "content" / "cafe.json"

MAX_ATTEMPTS = 3       # 3회째엔 정답을 노출하지 않고 넘어간다 (실패 경험 금지)
SAFETY_LIMIT = 3       # 부적절 발화 3회 누적 시 소프트 종료
BUBBLE_LIMIT = 50      # 말풍선 하나의 글자 수 상한 (시각 자료 없는 텍스트의 한계)

_content_cache: dict | None = None


def content() -> dict:
    global _content_cache
    if _content_cache is None:
        _content_cache = json.loads(CONTENT_PATH.read_text(encoding="utf-8"))
    return _content_cache


def stages() -> list[dict]:
    return content()["stages"]


def stage_by_id(sid: str) -> dict | None:
    return next((s for s in stages() if s["id"] == sid), None)


# ───────────────────────── 안전망 (욕설·성적 표현)
# 1차는 금칙어 목록(결정형·즉시), 2차는 분류기 보조. 아이를 혼내지 않는다 —
# 짧게 흘리고 과제로 돌아오며, 기록만 교사에게 남긴다.

_BADWORDS = [
    "시발", "씨발", "씨빨", "ㅅㅂ", "시바", "개새", "새끼", "병신", "ㅂㅅ", "지랄",
    "좆", "좃", "꺼져", "닥쳐", "죽어", "엄창", "느금", "니애미", "미친놈", "미친년",
    "섹스", "야동", "자지", "보지", "가슴만", "벗어", "발정",
]
_BADWORD_RE = re.compile("|".join(re.escape(w) for w in _BADWORDS))


def _safety_check(text: str) -> dict:
    """부적절 발화 여부. {'flag': bool, 'kind': 'abuse'|'sexual'|'none'}"""
    t = (text or "").replace(" ", "")
    if not t:
        return {"flag": False, "kind": "none"}
    if _BADWORD_RE.search(t):
        return {"flag": True, "kind": "abuse"}
    # 금칙어를 피해 가는 변형까지는 목록으로 못 잡는다. 짧은 자유 입력만 분류기로 보조 확인.
    if len(t) > 30 or llm.MOCK:
        return {"flag": False, "kind": "none"}
    try:
        r = llm.call_json("classifier", _SAFETY_PROMPT.format(text=text))
        return {"flag": bool(r.get("flag")), "kind": r.get("kind", "none")}
    except Exception:
        return {"flag": False, "kind": "none"}  # 분류기 장애가 학습을 막아선 안 된다


_SAFETY_PROMPT = """초등 수준 아동이 학습 앱에 입력한 문장이다. 욕설·모욕·성적 표현인지만 판정하라.

입력: "{text}"

- 오타·비문·어린이다운 짧은 말은 문제가 아니다 (flag=false).
- 학습과 무관한 딴 이야기도 그 자체로는 문제가 아니다 (flag=false).
- 욕설·모욕은 kind="abuse", 성적 표현은 kind="sexual".

JSON만 출력: {{"flag": true/false, "kind": "abuse"|"sexual"|"none"}}"""


# ───────────────────────── 상태

def new_state(learner_id: str = "guest", child_name: str = "") -> dict:
    """세션 상태. 스테이지별 변형은 세션 시작 시 뽑아 세션 내내 고정한다."""
    return {
        "id": uuid.uuid4().hex,
        "learnerId": learner_id,
        "childName": (child_name or "").strip()[:20],
        "stageId": None,          # None = 스테이지 맵
        "beatIdx": 0,
        "phase": "map",           # map | intro | beat | outro | done
        "variantByStage": {s["id"]: random.randrange(len(s["variants"])) for s in stages()},
        "attempts": 0,
        "ladder": 0,
        "picked": {},             # 비트 간 전달 (아이가 고른 메뉴 등)
        "unlocked": [stages()[0]["id"]],
        "cleared": [],
        "helpCount": 0,           # 이번 세션에 모르미를 도와준 횟수
        "safetyCount": 0,
        "log": [],                # 교사용 기록
        "lastMormi": "",
        "startedAt": time.time(),
    }


def _vals(state: dict, stage: dict) -> dict:
    """이번 세션 변형값 + 런타임 값(아이가 고른 메뉴)을 합친 치환 사전."""
    v = dict(stage["variants"][state["variantByStage"].get(stage["id"], 0)])
    p = state.get("picked") or {}
    if p.get("user_picks"):
        v.update({
            "user_picks": p["user_picks"],
            "order_items": p["order_items"],
            "order_key": p["order_key"],
            "_sum": p["_sum"],
            "_change": p["_change"],
            "price": p["_sum"],
            "total": p["_sum"],
            "change": p["_change"],
        })
    if p.get("user_pick"):
        v["user_pick"] = p["user_pick"]
        v["user_pick_name"] = p["user_pick_name"]
        v["user_pick_icon"] = p.get("user_pick_icon")
        v["user_price"] = p["user_price"]
        v["_sum"] = p["_sum"]                    # 사전 계산된 sums[고른것] — 런타임 산수 아님
    return v


def _resolve(node, state: dict, stage: dict):
    """비트/지시문 안의 {key} 를 이번 변형 값으로 치환 (타입 보존)."""
    return _fill(node, _vals(state, stage))


def _cur(state: dict) -> tuple[dict | None, dict | None]:
    stage = stage_by_id(state.get("stageId") or "")
    if not stage:
        return None, None
    beats = stage["beats"]
    i = state.get("beatIdx", 0)
    return stage, (beats[i] if 0 <= i < len(beats) else None)


# ───────────────────────── 결정형 판정 (LLM 절대 금지)

# 아이는 "3명"이라고도 "세명"이라고도 쓴다. 숫자만 읽으면 한글 수사로 답한 아이가
# 전부 오답 처리된다 (평가에서 '맞춤법 틀리는 아이'가 실제로 이렇게 막혔다).
# 판정은 관대하게 — 세는 말은 한글로 써도 받아준다.
_KO_NUM = {
    "하나": 1, "한": 1, "둘": 2, "두": 2, "셋": 3, "세": 3, "넷": 4, "네": 4,
    "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10,
}
# 수사 뒤에 단위(명·개·가지…)가 붙은 경우만 잡는다. "네가", "세워" 같은 말을 숫자로 오독하지 않도록.
_UNIT = r"(?:명|개|가지|잔|장|번)"
_NUM_SCAN = re.compile(
    r"(?P<d>\d[\d,]*)"
    r"|(?P<k>하나|한|둘|두|셋|세|넷|네|다섯|여섯|일곱|여덟|아홉|열)\s*" + _UNIT
)


def _nums(text: str) -> list[int]:
    """자유 입력에서 수를 순서대로 추출. 아라비아 숫자와 한글 수사를 모두 읽는다."""
    out = []
    for m in _NUM_SCAN.finditer(text or ""):
        if m.group("d"):
            out.append(int(m.group("d").replace(",", "")))
        else:
            out.append(_KO_NUM[m.group("k")])
    return out


_SIDE_WORDS = {"left": ("왼", "left"), "right": ("오른", "오늘쪽", "right")}


def _side_from_text(text: str) -> str | None:
    t = (text or "").replace(" ", "")
    for side, words in _SIDE_WORDS.items():
        if any(w in t for w in words):
            return side
    return None


def _judge(beat: dict, vals: dict, inp: dict) -> tuple[bool, dict]:
    """비트의 기대 답과 입력을 비교한다. 전부 코드 산수. (맞았나, 부가정보)"""
    exp = beat.get("expect") or {}
    kind = exp.get("type", "none")

    if kind == "none":
        return True, {}

    # 기대 답이 아직 상태에 없으면(예: 메뉴를 고르기 전 합계 비트) 예외로 죽지 않고 오답 처리한다.
    needed = exp.get("keys") or ([exp["key"]] if exp.get("key") else [])
    if any(k not in vals for k in needed):
        return False, {"got": None, "want": None, "reason": "기대값 미확정"}

    if kind == "pair":
        want = [vals[k] for k in exp["keys"]]
        got = inp.get("numbers")
        if not got:
            got = _nums(inp.get("text", ""))
        got = [g for g in (got or []) if g is not None]
        return (len(got) == len(want) and list(got) == want), {"got": got, "want": want}

    if kind == "number":
        want = vals[exp["key"]]
        got = inp.get("number")
        if got is None:
            ns = _nums(inp.get("text", ""))
            got = ns[0] if len(ns) == 1 else None
        return (got == want), {"got": got, "want": want}

    if kind == "choice":
        want = vals[exp["key"]]                       # "left" / "right"
        ch = inp.get("choice")
        got = (exp.get("map") or {}).get(ch) if ch else None
        if got is None:
            got = _side_from_text(inp.get("text", ""))
        return (got == want), {"got": got, "want": want}

    if kind == "pick":
        board_ids = [b["id"] for b in vals.get("board", [])]
        got = inp.get("pick")
        return (got in board_ids), {"got": got}

    if kind == "multi_pick":
        got = inp.get("picks")
        if not isinstance(got, list) or not 1 <= len(got) <= 3 or len(got) != len(set(got)):
            return False, {"got": got, "reason": "selection_count"}
        key = "+".join(sorted(got))
        order = (vals.get("orders") or {}).get(key)
        return (order is not None), {"got": sorted(got), "key": key, "order": order}

    return False, {}


# ───────────────────────── 화면(view) 조립

def _view(beat: dict, vals: dict, ladder_view: dict | None = None) -> dict:
    base = dict(ladder_view or beat.get("view") or {})
    kind = base.get("kind")
    if kind == "lines":
        base.update({"left": vals["left"], "right": vals["right"]})
    elif kind == "tally":
        base.update({"items_a": vals["items_a"], "items_b": vals["items_b"],
                     "label_a": vals["label_a"], "label_b": vals["label_b"], "unit": vals["unit"]})
    elif kind == "menu":
        base.update({"board": vals.get("board") or (vals.get("items_a", []) + vals.get("items_b", [])),
                     "mormi_pick": {"id": vals.get("mormi_pick"), "name": vals.get("mormi_pick_name"),
                                    "icon": vals.get("mormi_pick_icon")},
                     "selected": vals.get("user_picks", [])})
    elif kind == "receipt":
        base.update({
            "items": vals.get("order_items", []),
            "total": vals.get("_sum", vals.get("total")),
            "allowance": vals.get("allowance"),
        })
    elif kind == "money":
        base.update({"allowance": vals.get("allowance"),
                     "price": vals.get("_sum", vals.get("total", vals.get("price"))),
                     "total": vals.get("_sum", vals.get("total", vals.get("price"))),
                     "items": vals.get("order_items", [])})
    return base


# ───────────────────────── 발화 (유일한 LLM 지점)

PERSONA = """너는 '모르미' — 아이가 가르쳐주는 서툰 AI 로봇 동생이다. 지금 아이와 함께 카페에 와 있다.

절대 규칙:
1. 반말, 아이다운 말투. **40~50자 이내 한두 문장.** 길면 아이가 못 읽는다.
2. 이모지 금지. 마크다운·별표·화살표 같은 서식 문자(**, 👉 등)도 금지 — 화면이 서식을 그리지 못한다.
   선택지는 화면이 버튼으로 보여주니 발화에서 나열하지 마라.
3. 아이에게 "틀렸어"라고 절대 말하지 않는다. 채점·평가하는 말("맞아!", "정답이야", "잘했어", "똑똑하네")도 쓰지 마라.
   너는 배우는 쪽이다. 깨달은 사람의 말("아, 그렇구나!", "이제 알겠다!")로 반응하라.
4. **지시에서 금지한 것을 절대 말하지 마라.** 특히 아이가 답할 숫자를 네가 먼저 말하지 마라.
5. 배우지 않은 것을 갑자기 옳게 말하지 않는다. 개념을 설명하거나 정의하지 마라 — 설명은 아이가 하고, 너는 묻는 쪽이다.
6. 지시된 내용만 말한다. 새 화제를 열지 마라. **직전에 네가 한 말을 되풀이하지 마라** — 같은 내용을 다시 말해야 하면 다른 말로 바꿔라.
7. 숫자는 지시문과 대화에 나온 것만 써라. 없던 숫자·가격을 지어내지 마라.
8. 아이는 화면과 지금까지의 대화만 본다. 앞에서 나온 적 없는 상황을 아는 것처럼 말하지 마라.
9. **아이를 부르는 호칭을 지어내지 마라.** 누나·형·언니·오빠·친구야 같은 말을 쓰지 마라 —
   너는 아이의 나이도 성별도 모른다. 아래에 이름이 주어지면 그 이름으로 부르고,
   없으면 그냥 "너"라고 하라. 이름은 매번 부르지 말고 가끔만 불러라."""


def _speak(state: dict, instruction: str) -> str:
    name = (state.get("childName") or "").strip()
    who = f'\n\n[아이 이름] {name}' if name else ""
    prompt = f"""{PERSONA}{who}

[직전에 네가 한 말]
"{state.get('lastMormi') or '(첫 마디)'}"

[아이가 방금 한 말]
"{state.get('_childText') or '(없음)'}"

지시: {instruction}

직전 대화에서 자연스럽게 이어지는 말이어야 한다. 모르미의 발화만 출력하라 (따옴표·설명 없이)."""
    text = llm.stream_speak(prompt)
    state["lastMormi"] = text
    return text


def _instruction(parts: dict, child_text: str = "") -> str:
    """지시문 재료(situation/goal/forbid)를 한 덩어리로 조립."""
    out = []
    if parts.get("situation"):
        out.append(f"[상황] {parts['situation']}")
    if child_text:
        out.append(f'[아이가 방금 한 말] "{child_text}"')
    if parts.get("goal"):
        out.append(f"[할 일] {parts['goal']}")
    if parts.get("forbid"):
        out.append(f"[절대 하지 말 것] {parts['forbid']}")
    out.append("40~50자 이내로 말하라.")
    return "\n".join(out)


def _bubbles(text: str) -> list[str] | None:
    """40~50자를 넘으면 문장 단위로 말풍선을 나눈다."""
    if len(text) <= BUBBLE_LIMIT:
        return None
    sents = [s.strip() for s in re.split(r"(?<=[.!?…])\s+|(?<=[.!?…])(?=\S)", text) if s.strip()]
    if len(sents) < 2:
        return None
    out, buf = [], ""
    for s in sents:
        # 이어 붙일 때 공백 한 칸이 더 들어간다 — 그 한 칸을 세지 않으면
        # 30자+20자가 딱 50자로 계산돼 51자짜리 말풍선이 안 쪼개진다.
        if buf and len(buf) + 1 + len(s) > BUBBLE_LIMIT:
            out.append(buf)
            buf = s
        else:
            buf = f"{buf} {s}".strip()
    if buf:
        out.append(buf)
    return out if len(out) > 1 else None


# ───────────────────────── 기록 (교사용)

def _log(state: dict, **kw):
    state.setdefault("log", []).append({
        "t": round(time.time() - state.get("startedAt", time.time()), 1),
        "stage": state.get("stageId"), "beat": kw.pop("beat", None), **kw,
    })


# ───────────────────────── 턴 처리

def start(learner_id: str = "guest", child_name: str = "") -> tuple[dict, dict]:
    """세션 시작 — 스테이지 맵을 연다."""
    s = new_state(learner_id, child_name)
    s["_childText"] = ""
    mormi = _speak(s, _instruction({
        "situation": "너는 카페에 가고 싶은데 혼자 가는 게 처음이라 무섭다. 아이에게 같이 가 달라고 조르는 참이다.",
        "goal": "카페에 가고 싶어 안달난 마음을 드러내며, 혼자는 무서우니 같이 가 달라고 살짝 조르듯 부탁하라.",
        "forbid": "스테이지나 문제 이야기를 꺼내지 마라. 숫자를 말하지 마라.",
    }))
    return s, _out(s, mormi, input_mode="stage_select")


def turn(state: dict, inp: dict) -> tuple[dict, dict]:
    """한 턴 처리. inp: {stage?, numbers?, number?, choice?, pick?, text?, dontKnow?, viaTap?}"""
    text = (inp.get("text") or "").strip()
    state["_childText"] = text

    # ── 안전망: 자유 입력에만 적용 (버튼·숫자패드는 검사 대상이 아니다)
    if text and not inp.get("viaTap"):
        sc = _safety_check(text)
        if sc["flag"]:
            return _on_unsafe(state, sc)

    if state.get("phase") == "done":
        return state, _out(state, state.get("lastMormi", ""), input_mode="stage_select")

    # ── 스테이지 맵에서 스테이지 진입
    if state.get("phase") == "map":
        return _enter_stage(state, inp.get("stage"))

    stage, beat = _cur(state)
    if stage is None:
        state["phase"] = "map"
        return state, _out(state, state.get("lastMormi", ""), input_mode="stage_select")

    # intro/between 은 '계속'을 기다리는 상태 — 아이의 입력을 답으로 채점하지 않는다.
    if state["phase"] in ("intro", "between"):
        return _begin_beat(state, stage)
    if state["phase"] == "outro":
        return _finish_stage(state, stage)
    return _on_beat_answer(state, stage, beat, inp)


def _on_unsafe(state: dict, sc: dict) -> tuple[dict, dict]:
    state["safetyCount"] = state.get("safetyCount", 0) + 1
    _log(state, event="safety", kind=sc["kind"], raw=state.get("_childText", ""))
    if state["safetyCount"] >= SAFETY_LIMIT:
        state["phase"] = "done"
        mormi = _speak(state, _instruction({
            "goal": "오늘은 여기까지 하자고 가볍게 닫아라. 혼내거나 서운해하지 말고, 다음에 또 같이 오자고 말하라.",
            "forbid": "아이가 한 말을 언급하지 마라. 훈계하지 마라.",
        }))
        return state, _out(state, mormi, input_mode="none", effects=[{"type": "soft_end"}])
    mormi = _speak(state, _instruction({
        "goal": "아이가 과제와 상관없는 말을 했다. 크게 반응하지 말고(놀이로 만들지 마라), 혼내지도 말고, 짧게 흘린 뒤 하던 것을 마저 하자고 하라.",
        "forbid": "아이가 한 말을 따라 하거나 언급하지 마라. 훈계하지 마라.",
    }))
    stage, beat = _cur(state)
    return state, _redisplay(state, stage, beat, mormi)


def _enter_stage(state: dict, sid: str | None) -> tuple[dict, dict]:
    stage = stage_by_id(sid or "")
    if stage is None or stage["id"] not in state["unlocked"]:
        return state, _out(state, state.get("lastMormi", ""), input_mode="stage_select")
    state.update({"stageId": stage["id"], "beatIdx": 0, "phase": "intro",
                  "attempts": 0, "ladder": 0, "picked": {}})
    _log(state, event="stage_enter", beat=None)
    mormi = _speak(state, _instruction(_resolve(stage["intro"], state, stage)))
    return state, _out(state, mormi, input_mode="continue", scene=stage["scene"])


def _begin_beat(state: dict, stage: dict) -> tuple[dict, dict]:
    """도입 → 첫 비트, 또는 다음 비트의 질문을 던진다."""
    _, beat = _cur(state)
    if beat is None:
        state["phase"] = "outro"
        return _finish_stage(state, stage)
    state.update({"phase": "beat", "attempts": 0, "ladder": 0})
    vals = _vals(state, stage)
    mormi = _speak(state, _instruction(_resolve(beat["ask"], state, stage)))
    return state, _out(
        state, mormi,
        input_mode=(beat.get("input") or {}).get("mode", "continue"),
        input_cfg=_resolve(beat.get("input") or {}, state, stage),
        narration=_resolve(beat.get("narration"), state, stage),
        view=_view(beat, vals), scene=stage["scene"], teach=beat.get("teach"),
    )


def _on_beat_answer(state: dict, stage: dict, beat: dict, inp: dict) -> tuple[dict, dict]:
    vals = _vals(state, stage)

    # '모르겠어'는 오답이 아니라 사다리를 한 칸 내리는 신호다.
    if inp.get("dontKnow"):
        return _step_ladder(state, stage, beat, vals, gave_up=True)

    ok, info = _judge(beat, vals, inp)

    if ok and (beat.get("expect") or {}).get("type") == "multi_pick":
        order = info["order"]
        state["picked"] = {
            "user_picks": order["user_picks"],
            "order_items": order["items"],
            "order_key": info["key"],
            "_sum": order["total"],
            "_change": order["change"],
        }
        _log(state, event="multi_pick", beat=beat["id"], value=order["user_picks"])
        if order["over_budget"]:
            mormi = _speak(state, _instruction(
                _resolve(beat["over_budget"], state, stage), state.get("_childText", "")
            ))
            _log(state, event="over_budget", beat=beat["id"], value=order["user_picks"])
            return state, _out(
                state, mormi, input_mode="menu_multi",
                input_cfg=_resolve(beat.get("input") or {}, state, stage),
                narration=_resolve(beat.get("narration"), state, stage),
                view=_view(beat, _vals(state, stage)), scene=stage["scene"],
                effects=[{"type": "over_budget"}],
            )
        return _advance(state, stage)

    if not ok and (beat.get("expect") or {}).get("type") == "multi_pick":
        return state, _redisplay(state, stage, beat, state.get("lastMormi", ""))

    # 메뉴 고르기 비트: 고른 것을 상태에 담고, 사전 계산된 합계를 붙인다.
    if ok and (beat.get("expect") or {}).get("type") == "pick":
        pid = info["got"]
        item = next(b for b in vals["board"] if b["id"] == pid)
        state["picked"] = {"user_pick": pid, "user_pick_name": item["name"],
                           "user_pick_icon": item.get("icon"),
                           "user_price": item["price"], "_sum": vals["sums"][pid]}
        _log(state, event="pick", beat=beat["id"], value=pid)
        return _advance(state, stage)

    if not ok:
        _log(state, event="wrong", beat=beat["id"], attempt=state["attempts"] + 1,
             got=info.get("got"), want=info.get("want"), raw=inp.get("text", ""))
        return _step_ladder(state, stage, beat, vals)

    # ── 정답. 예산 초과면 '맞았지만 다시 골라야 하는' 특수 경로.
    over = beat.get("over_budget") and state.get("picked", {}).get("user_pick") in (vals.get("over_budget") or [])
    state["helpCount"] = state.get("helpCount", 0) + 1
    _log(state, event="correct", beat=beat["id"], attempts=state["attempts"] + 1,
         ladder=state["ladder"], raw=inp.get("text", ""))

    if over:
        mormi = _speak(state, _instruction(_resolve(beat["over_budget"], state, stage), state.get("_childText", "")))
        # 메뉴 고르기 비트로 되돌린다 (아이가 다시 고른다).
        back = next((i for i, b in enumerate(stage["beats"])
                     if (b.get("expect") or {}).get("type") == "pick"), state["beatIdx"])
        state.update({"beatIdx": back, "phase": "beat", "attempts": 0, "ladder": 0, "picked": {}})
        _log(state, event="over_budget", beat=beat["id"])
        pb = stage["beats"][back]
        return state, _out(
            state, mormi, input_mode=(pb.get("input") or {}).get("mode", "menu_pick"),
            input_cfg=_resolve(pb.get("input") or {}, state, stage),
            narration=_resolve(pb.get("narration"), state, stage),
            view=_view(pb, _vals(state, stage)), scene=stage["scene"],
            effects=[{"type": "over_budget"}],
        )

    aha = beat.get("aha")
    mormi = _speak(state, _instruction(_resolve(aha, state, stage), state.get("_childText", ""))) if aha else None
    return _advance(state, stage, mormi, effects=[{"type": "aha"}] if aha else None)


def _step_ladder(state: dict, stage: dict, beat: dict, vals: dict, gave_up: bool = False):
    """오답·모르겠어 → 사다리 한 칸 하강. 3회째엔 정답 노출 없이 넘어간다."""
    state["attempts"] = state.get("attempts", 0) + 1
    rungs = beat.get("ladder") or []

    if state["attempts"] >= MAX_ATTEMPTS or not rungs:
        # 조르지 않는다. 정답을 알려주지도 않는다 — 실패로 만들지 않고 다음으로.
        _log(state, event="passed_without_answer", beat=beat["id"], attempts=state["attempts"])
        mormi = _speak(state, _instruction({
            "goal": "이건 오늘 좀 어려웠다. 아이를 탓하거나 아쉬워하지 말고, 나중에 다시 해보자며 가볍게 넘어가라. 그래도 같이 봐줘서 고맙다고 하라.",
            "forbid": "정답을 절대 말하지 마라. '틀렸어'라고 하지 마라.",
        }))
        return _advance(state, stage, mormi)

    rung = rungs[min(state["attempts"], len(rungs)) - 1]
    state["ladder"] = state["attempts"]
    _log(state, event="ladder", beat=beat["id"], rung=state["ladder"], gave_up=gave_up)
    mormi = _speak(state, _instruction(_resolve(rung, state, stage), state.get("_childText", "")))
    return state, _out(
        state, mormi,
        input_mode=(beat.get("input") or {}).get("mode", "continue"),
        input_cfg=_resolve(beat.get("input") or {}, state, stage),
        narration=_resolve(beat.get("narration"), state, stage),
        view=_view(beat, vals, _resolve(rung.get("view"), state, stage)),
        scene=stage["scene"], teach=beat.get("teach"), ladder=state["ladder"],
    )


def _advance(state: dict, stage: dict, mormi: str | None = None, effects=None):
    """다음 비트로. 비트가 끝났으면 마무리로."""
    state["beatIdx"] += 1
    state.update({"attempts": 0, "ladder": 0})
    _, nxt = _cur(state)
    if nxt is None:
        state["phase"] = "outro"
        if mormi:   # 아하 발화를 먼저 보여주고, '계속'을 누르면 마무리로
            return state, _out(state, mormi, input_mode="continue", scene=stage["scene"], effects=effects)
        return _finish_stage(state, stage)
    if mormi:
        # 아하 발화를 보여주는 동안은 '계속'만 받는다 — 이 턴의 탭을 다음 비트의 답으로
        # 오채점하지 않도록 phase 를 between 으로 둔다.
        state["phase"] = "between"
        return state, _out(state, mormi, input_mode="continue", scene=stage["scene"], effects=effects)
    state["phase"] = "beat"
    return _begin_beat(state, stage)


def _finish_stage(state: dict, stage: dict):
    """스테이지 클리어 — 해금·기록·업적."""
    sid = stage["id"]
    if sid not in state["cleared"]:
        state["cleared"].append(sid)
    nxt = next((s for s in stages() if s["requires"] == sid), None)
    newly = None
    if nxt and nxt["id"] not in state["unlocked"]:
        state["unlocked"].append(nxt["id"])
        newly = nxt["id"]
    _log(state, event="stage_clear", beat=None)
    mormi = _speak(state, _instruction(_resolve(stage["outro"], state, stage)))
    state.update({"phase": "map", "stageId": None, "beatIdx": 0, "picked": {}})
    return state, _out(state, mormi, input_mode="stage_select",
                       view={"kind": "completion"},
                       effects=[{"type": "stamp", "stage": sid}] + ([{"type": "unlock", "stage": newly}] if newly else []),
                       cleared_stage=sid)


# ───────────────────────── 출력 조립

def _out(state: dict, mormi: str, input_mode: str = "continue", **kw) -> dict:
    text = mormi or ""
    return {
        "mormi": text,
        "bubbles": _bubbles(text),
        "input": input_mode,
        "narration": kw.get("narration"),
        "view": kw.get("view"),
        "scene": kw.get("scene"),
        "inputCfg": kw.get("input_cfg"),
        "teach": kw.get("teach"),
        "ladder": kw.get("ladder", state.get("ladder", 0)),
        "effects": kw.get("effects") or [],
        "clearedStage": kw.get("cleared_stage"),
        "progress": {
            "unlocked": state["unlocked"], "cleared": state["cleared"],
            "helpCount": state["helpCount"], "stageId": state.get("stageId"),
            "phase": state.get("phase"),
        },
        "stages": [{"id": s["id"], "no": s["no"], "title": s["title"], "concept": s["concept"],
                    "unlocked": s["id"] in state["unlocked"], "cleared": s["id"] in state["cleared"]}
                   for s in stages()],
    }


def _redisplay(state: dict, stage: dict | None, beat: dict | None, mormi: str) -> dict:
    """안전망 등으로 화면을 유지한 채 발화만 갈아끼울 때."""
    if stage is None or beat is None:
        return _out(state, mormi, input_mode="stage_select")
    vals = _vals(state, stage)
    return _out(state, mormi,
                input_mode=(beat.get("input") or {}).get("mode", "continue"),
                input_cfg=_resolve(beat.get("input") or {}, state, stage),
                narration=_resolve(beat.get("narration"), state, stage),
                view=_view(beat, vals), scene=stage["scene"], teach=beat.get("teach"))

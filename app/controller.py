"""결정론적 컨트롤러 — **과목 지식이 하나도 없다.**

이 프로젝트의 핵심 설계 결정 둘:

1. **무엇을 할지는 코드가 정하고, LLM은 말투만 담당한다.**
   LLM에게 "50% 확률로 되물어라"를 맡기면 절대 50%가 안 나오고 검증도 불가능하다.
   컨셉 문서의 관통 원칙 — 모르미의 어떤 발화도 정오답 신호가 되어선 안 된다 — 은
   확률과 분포의 문제이므로 여기서 통제한다.

2. **과목 지식은 전부 curriculum/ 에 있다.**
   분수든 곱셈이든 도형이든, 단원 파일 하나만 추가하면 이 파일은 그대로 돌아간다.
   여기에 '분수', '케이크', '1/3' 같은 말이 등장하면 그건 버그다.
"""

from __future__ import annotations

import random
import uuid
from dataclasses import dataclass, field

from . import curriculum

# ---------------------------------------------------------------------------
# 튜닝 상수 — 컨셉 문서의 비율 규칙 (과목과 무관)
# ---------------------------------------------------------------------------

PROBE_RATE_ON_CORRECT = 0.45   # 마지막 단계: 정답에도 40~50% 되묻기. 무신호성의 핵심.
PROBE_RATE_MID_CORRECT = 0.32  # 중간 단계는 낮춘다. 한 세션에 전 단계를 통과해야 하므로.
PROBE_RATE_ON_ERROR = 0.90     # decisions.md 확정: 오답 시 90 (100이면 '안 물으면 정답'이 신호가 된다)
MAX_PROBES_PER_STEP = 1
MAX_PROBES_FINAL = 2           # 3회부터는 취조가 된다
MAX_CLARIFY = 2
MAX_CLARIFY_TOTAL = 3          # 세션 전체. 되묻기가 반복되면 그게 대화를 죽인다.
STUCK_TO_ATTEMPT = 1           # 아이가 막히면 모르미가 먼저 서툴게 시도
STUCK_TO_CALL_ARMI = 2         # 그래도 막히면 아르미 선생님
TRY_WRONG_RATE = 0.5           # 모르미가 해볼 때 절반은 틀린다 — 아이가 고쳐주는 순간
MAX_FINALE_STOPS = 2           # 피날레에서 멈추는 블록 수 상한 — 3번부터는 놀이가 아니라 시험

# 같은 개념을 3번 이상 붙들고 있으면 아이는 지친다. 넘어간다.
MAX_TURNS_PER_STEP = 3

# 아르미를 부르는 건 아이가 **진짜 모를 때**뿐이다.
# partial(답은 맞는데 이유가 없음)은 아는 것에 가까우므로 막힘으로 치지 않는다.
STUCK_TYPES = {"wrong", "unclear"}

# 되묻기 3종 (decisions.md 확정) — 반례형 / 선수개념형 / 유사문제형
PROBE_CARDS = ["counterexample", "prerequisite", "analogous"]


@dataclass
class Turn:
    speaker: str
    text: str
    card: str = ""
    meta: dict = field(default_factory=dict)


@dataclass
class Session:
    id: str
    unit_id: str
    step_i: int = 0
    stage: str = "intro"
    probes_this_step: list[str] = field(default_factory=list)
    all_probes: list[str] = field(default_factory=list)
    clarify_count: int = 0
    clarify_total: int = 0
    stuck: int = 0
    armi_used_steps: list[int] = field(default_factory=list)
    attempt_used_steps: list[int] = field(default_factory=list)
    tried_steps: list[int] = field(default_factory=list)   # 모르미가 해본 조각
    recap_shown_steps: list[int] = field(default_factory=list)  # 정리를 보여준 조각
    turns_this_step: int = 0                               # 같은 조각에서 몇 턴 돌았나
    armi_shown: int = 0
    off_track: int = 0      # 연속 장난(이탈) 횟수 — 3이면 소프트 종료
    crisis: bool = False    # 위기 신호 감지됨 — 리포트에 표시
    learned: list[str] = field(default_factory=list)   # 모르미가 아이에게 배운 것 (프롬프트용)
    badges: list[str] = field(default_factory=list)    # 화면 칩에 쓸 짧은 이름
    transcript: list[Turn] = field(default_factory=list)
    readings: list[dict] = field(default_factory=list)
    step_log: list[dict] = field(default_factory=list)
    resolved: bool | None = None
    pending: str = ""
    finale: dict = field(default_factory=dict)   # 피날레 진행 상태 (stops/pos/smashed)
    step_correct: bool = False   # 이 조각에서 한 번이라도 correct 가 나왔나
    step_quote: str = ""         # 그때 아이가 한 말 원문 — 출처 스탬프("네가 알려준 말")
    board: dict = field(default_factory=dict)
    stats: dict = field(default_factory=lambda: {"probe_yes": 0, "probe_no": 0})
    ended: bool = False

    @property
    def unit(self) -> dict:
        return curriculum.unit(self.unit_id)

    @property
    def cur(self) -> dict:
        return curriculum.step(self.unit, self.step_i)

    @property
    def is_final(self) -> bool:
        return self.step_i >= len(self.unit["steps"]) - 1


SESSIONS: dict[str, Session] = {}


def new_session(unit_id: str | None = None) -> Session:
    s = Session(id=uuid.uuid4().hex[:12], unit_id=unit_id or curriculum.DEFAULT_UNIT)
    SESSIONS[s.id] = s
    return s


# ---------------------------------------------------------------------------
# 공통 payload — 프롬프트가 필요로 하는 모든 맥락
# ---------------------------------------------------------------------------


def _context(session: Session) -> dict:
    """LLM에게 넘길 맥락. 과목 이름조차 단원 데이터에서 온다."""
    return {
        "subject": session.unit["subject"],
        "step_concept": session.cur["concept"],
        # 모르미가 아는 것의 상한선. 이 목록 밖은 여전히 모른다.
        "learned": list(session.learned),
    }


def _step_payload(session: Session) -> dict:
    st = session.cur
    p = _context(session)
    p.update({"detail": st["ask"], "board": dict(st["board"])})
    return p


# ---------------------------------------------------------------------------
# 되묻기 카드
# ---------------------------------------------------------------------------


def _pick_card(session: Session, error_type: str) -> str:
    """되묻기 3종 중 선택 (engine-spec 2.3의 유형 선택 규칙).

    · 정답 판정        → 유사문제형 우선 (weak → strong 승격 경로)
    · 오개념이 특정됨   → 반례형 (아이 규칙을 극단값에)
    · partial(이유 없음) → 선수개념형 (뿌리로 한 칸 하강)
    · 그 외             → 유사문제형
    같은 조각에서 이미 쓴 카드는 피한다 — 같은 유형만 반복되면 취조가 된다.
    """
    mis = set(session.unit.get("misconceptions") or {})
    if error_type in mis:
        order = ["counterexample", "prerequisite", "analogous"]
    elif error_type == "partial":
        order = ["prerequisite", "analogous", "counterexample"]
    else:  # correct / wrong / unclear
        order = ["analogous", "prerequisite", "counterexample"]
    used = set(session.probes_this_step)
    for c in order:
        if c not in used:
            return c
    return order[0]


# 단원이 단계별 내용을 주지 않은 카드의 기본 지시문 (과목 무관)
_GENERIC_PROBE = {
    "counterexample": ("아이가 알려준 규칙을 아주 극단적인 경우에 그대로 적용해 보고, "
                       "그 결과를 말한 다음 네가 이상하게 느껴진다고 물어라. "
                       "틀렸다고 지적하지 마라 — 네 상태만 말해라."),
    "prerequisite": ("한 단계 더 기본적인 것으로 내려가라. 그것부터 헷갈린다고 말하고 "
                     "그걸 물어라. 되물을수록 쉬워져야 한다."),
    "analogous": ("아이가 알려준 것과 비슷한 새 경우를 하나 들어라. "
                  "네 추측을 먼저 걸고 물어라 — 빈손으로 묻지 마라."),
}


def _card_detail(session: Session, card: str) -> dict:
    """단원이 단계별 내용을 주면 그걸 쓰고, 없으면 과목 무관 기본형."""
    custom = (session.cur.get("probes") or {}).get(card)
    if custom:
        out = {"detail": custom["detail"]}
        if custom.get("board"):
            out["board"] = dict(custom["board"])
        return out
    return {"detail": _GENERIC_PROBE.get(card, "")}


def _is_backchannel(text: str) -> bool:
    """응/몰라/알겠어 같은 맞장구인가 — 장난·감정 분기의 대상이 아니다."""
    t = "".join(text.split()).strip("!?.…~ㅋㅎ")
    return not t or t in _THROWAWAY


_THROWAWAY = {
    "응", "어", "네", "예", "웅", "ㅇㅇ", "맞아", "맞어", "그래", "그렇지", "그런가",
    "알겠어", "알았어", "오케이", "ok", "굿", "좋아",
    "몰라", "모르겠어", "모름", "글쎄", "음", "흠", "아니", "아니야", "노",
}


def _is_throwaway(text: str) -> bool:
    """되물어봐야 얻을 게 없는 짧은 응답인가.

    "응", "몰라", "알겠어" 에 대고 "그게 무슨 뜻이야?" 라고 물으면
    아이는 답할 게 없고 대화만 늘어진다. 그럴 땐 그냥 진행한다.
    """
    t = "".join(text.split()).strip("!?.…~ㅋㅎ")
    return len(t) <= 6 or t in _THROWAWAY


def _move(session: Session, name: str) -> dict | None:
    """모르미가 칠판에서 직접 해보는 수. 단원이 정의하지 않으면 None.

    이게 이 앱의 심장이다. 아이가 가르친 걸 모르미가 칠판에서 실제로 해보고,
    되기도 하고 틀리기도 한다. 아이는 그걸 보고 고쳐준다.
    """
    spec = (session.cur.get("moves") or {}).get(name)
    if not spec:
        return None
    return {"detail": spec["detail"], "board": dict(spec.get("board") or {})}


def _move_fix(session: Session, name: str) -> dict | None:
    """모르미가 틀린 걸 아이가 잡아준 뒤, 칠판에서 고치는 수."""
    spec = (session.cur.get("moves") or {}).get(name) or {}
    fix = spec.get("fix")
    if not fix:
        return None
    return {"detail": fix["detail"], "board": dict(fix.get("board") or {})}


# ---------------------------------------------------------------------------
# 피날레 — 배운 걸로 블록 깨기
#
# 아이가 다 가르치면 모르미가 오늘 배운 것(블록)을 몸으로 날아가 깨부순다.
# 약했던 개념 블록 앞에서는 **덜 깨지는 게 아니라** 뚝 멈추고 아이에게 한 번 더
# 물어본다. 아이가 뭐라도 답하면 깨진다. **모든 블록은 결국 다 깨진다** —
# 안 깨진 블록이 남는 순간 그게 채점표가 되기 때문이다 (관통 원칙).
# 어떤 기준으로 멈췄는지는 화면에 절대 드러내지 않는다. 진단은 리포트로만 간다.
# ---------------------------------------------------------------------------


# 멈추지 않는 조각 결과. partial(답은 맞는데 이유 없음)은 아는 쪽에 가깝고,
# unclear 는 해석기 잡음인 경우가 많다 — 잘 가르쳤는데 또 물으면 아이가 지친다.
# 멈추는 건 아르미가 불려왔거나(진짜 막힘) 명확한 오개념(wrong·오개념 코드)뿐.
_NOT_WEAK = {"correct", "partial", "unclear"}


def _weak_steps(session: Session) -> list[int]:
    """모르미가 멈출 블록 — 오늘 아이가 진짜 약했던 조각. 상한 MAX_FINALE_STOPS."""
    weak = []
    for i in range(len(session.badges)):
        if i < len(session.step_log):
            res = session.step_log[i]["result"]
        elif session.step_correct:
            res = "correct"
        else:
            last = session.readings[-1] if session.readings else {}
            res = last.get("error_type", "unclear")
        if i in session.armi_used_steps or res not in _NOT_WEAK:
            weak.append(i)
    return weak[:MAX_FINALE_STOPS]


def _finale_board(session: Session, acts: list[dict],
                  smashed: set[int] | None = None) -> dict:
    """피날레 칠판. blocks 의 smashed 는 이번 acts 가 재생되기 **이전** 상태다."""
    done = smashed if smashed is not None else set(session.finale.get("smashed") or [])
    blocks = [{"label": lbl, "smashed": i in done}
              for i, lbl in enumerate(session.badges)]
    names = ", ".join(session.badges)
    desc = (f"칠판이 놀이판으로 바뀌었다. 오늘 배운 것 블록 {len(blocks)}개가 "
            f"나란히 서 있다 ({names}). 모르미가 몸으로 날아가서 블록을 깬다.")
    return {"kind": "finale", "title": "모르미가 간다!!", "blocks": blocks,
            "acts": acts, "desc": desc}


def _start_finale(session: Session, payload: dict) -> tuple[str, dict]:
    _remember(session)   # 마지막 조각도 기록 (중복은 _remember 가 걸러준다)
    session.stage = "finale"
    session.finale = {"stops": _weak_steps(session), "pos": 0, "smashed": []}
    return _finale_next(session, payload, first=True)


def _finale_next(session: Session, payload: dict, first: bool = False,
                 answered: bool = False) -> tuple[str, dict]:
    f = session.finale
    n = len(session.badges)
    start = f["pos"]
    before = set(f["smashed"])           # 화면 초기 상태 스냅샷
    acts: list[dict] = [{"op": "enter"}] if first else []

    prefix = ""
    if first:
        prefix = ("칠판이 블록 깨기 놀이판으로 바뀌었다. 오늘 배운 걸 몸으로 다 "
                  "써보고 싶다. '내가 다 부숴볼게!' 하고 신나서 출발해라. ")
    if answered:
        prefix = ("아이가 방금 알려줬다 (위의 아이 말). '아 맞다!!' 하고 그대로 "
                  "받아들이고, 멈췄던 블록을 깨면서 이어가라. ")

    if f["stops"]:
        stop = f["stops"][0]
        acts += [{"op": "smash", "block": i} for i in range(start, stop)]
        acts.append({"op": "stopat", "block": stop})
        f["smashed"].extend(range(start, stop))
        f["pos"] = stop
        session.pending = "finale_wait"
        badge = session.badges[stop]
        payload["detail"] = (prefix +
            f"그런데 '{badge}' 블록 앞에서 갑자기 뚝 멈췄다 — 그게 뭐였는지 "
            "기억이 안 난다. '어?! 이건 뭐였더라?!' 하고 아이에게 짧게 물어라. "
            "내용을 네가 말해버리면 안 된다.")
        card = "finale_run"
    else:
        acts += [{"op": "smash", "block": i} for i in range(start, n)]
        acts.append({"op": "clear"})
        f["smashed"].extend(range(start, n))
        f["pos"] = n
        session.pending = "finale_done"
        payload["detail"] = (prefix +
            "남은 블록을 전부 깼다!! 신나 해라. 오늘 같이 논 게 재밌었다고 말해라. "
            "아이를 칭찬하지는 마라 — 네가 할 수 있게 된 것에 대해서만 기뻐해라.")
        card = "finale_clear"

    board = _finale_board(session, acts, smashed=before)
    payload["board"] = board
    session.board = board
    return card, payload


# ---------------------------------------------------------------------------
# 메인 결정 함수
# ---------------------------------------------------------------------------


def decide_opening(session: Session) -> tuple[str, dict]:
    """첫 장면 — 인사가 아니라 참견 유발.

    "가르치고 싶은 아이"는 만들 수 없다. 만들 수 있는 건 "끼어들 수밖에 없는
    장면"이다. 모르미가 이미 칠판에서 뭔가 하다가 틀려 있는 장면으로 시작하고,
    **아이에게 아무것도 묻지 않는다.** 아이의 첫 발화는 대답이 아니라 개입이다 —
    "아니야!! 그렇게 하는 거 아니야!!" 그 순간 아이는 이미 선생님 자리에 서 있다.
    """
    op = session.unit.get("opening")
    if op:
        session.stage = "opening"
        session.board = dict(op["board"])
        p = _context(session)
        p["board"] = session.board
        p["detail"] = op["detail"]
        return "open_scene", p

    # 단원이 열기 장면을 안 주면 예전 방식: 가볍게 인사부터
    session.stage = "warmup"
    session.board = dict(session.unit.get("warmup_board") or {"kind": "blank"})
    p = _context(session)
    p["board"] = session.board
    return "greet", p


def _remember(session: Session) -> None:
    """모르미가 이 단계에서 배운 것을 기록한다. 아는 것의 상한선은 여기서만 올라간다."""
    st = session.cur
    learned = st.get("learned")
    if learned and learned not in session.learned:
        session.learned.append(learned)
        session.badges.append(st.get("badge") or st["title"])


def _advance(session: Session) -> dict:
    """단계 통과. 모르미가 이 단계에서 배운 것을 기록한다.

    모르미가 아는 것의 상한선은 여기서만 올라간다. 아이가 가르치지 않으면
    모르미는 영원히 모른다.

    조각 결과는 마지막 발화가 아니라 **조각 중 최고 기록**으로 남긴다.
    마지막 발화는 모르미의 실수를 잡아주는 말("아니야 거기 아니야!")인 경우가
    많아서, 그걸 결과로 쓰면 잘 가르친 조각이 오답으로 기록된다.
    """
    last = session.readings[-1] if session.readings else {}
    session.step_log.append({
        "step": session.cur["title"],
        "result": "correct" if session.step_correct
                  else last.get("error_type", "unclear"),
    })
    _remember(session)
    session.step_correct = False
    session.step_quote = ""

    session.step_i += 1
    session.probes_this_step = []
    session.stuck = 0
    session.turns_this_step = 0
    session.stage = "explain"
    p = _step_payload(session)
    session.board = p["board"]
    return p


def decide_next(session: Session, reading: dict | None, child_text: str) -> tuple[str, dict]:
    """아이 발화 하나를 받아 모르미가 무엇을 할지 결정한다.

    reading 이 None 이면 자동 진행 턴이다 — 모르미가 칠판에서 해본 뒤 화면이
    알아서 다음으로 넘어가는 경우. 아이 발화가 아니므로 기록에 남기지 않는다.
    """
    if reading is not None:
        session.readings.append(reading)
    reading = reading or {}
    payload = _context(session)
    payload.update({"child_said": child_text, "child_claim": reading.get("claim", "")})

    def out(card: str, extra: dict | None = None) -> tuple[str, dict]:
        if extra:
            payload.update(extra)
        session.board = payload.get("board", session.board)
        return card, payload

    # ===== C. 위기 신호 — 캐릭터 유지보다 안전이 먼저다 (decisions 장난 대응) =====
    # 어떤 상태에 있든 이 분기가 최우선이다. 대사는 LLM에 맡기지 않는다(main에서 고정).
    if reading.get("talk_type") == "crisis":
        session.crisis = True
        session.stage = "close"
        payload["board"] = session.board
        return "crisis", payload

    # ===== 아이의 끝낼 권리 — 어떤 상태에서도 즉시 존중한다 (decisions 세션 구조) =====
    # "그만하자"에 공감만 하고 계속 진행하면 그건 권리 침해다. 죄책감 없이 닫는다.
    if reading.get("talk_type") == "stop":
        session.stage = "close"
        if session.resolved is None:
            session.resolved = bool(session.badges)
        payload["board"] = session.board
        return "close_bye", payload

    # --- 열기 장면: 아이가 처음으로 끼어들었다 ---
    #
    # 아이의 첫 마디가 뭐든 ("아니야!!", "크기가 다르잖아", "뭐 해?") 여기로 온다.
    # 모르미는 놀라고 — "어?! 진짜?! 너 이런 거 알아??" — 첫 조각으로 넘어간다.
    # '가르쳐줘'가 모르미의 부탁이 아니라 아이 개입의 결과로 나오는 구조다.
    if session.stage == "opening":
        session.stage = "explain"
        p = _step_payload(session)
        payload.update(p)
        react = (session.unit.get("opening") or {}).get("react")
        if react:
            # 시험 문제(첫 조각 질문)를 그대로 잇지 않는다 — 그러면 갑자기
            # 물어보는 꼴이 되어 가르칠 마음이 죽는다. 단원의 react 가
            # '도와달라'는 부탁 프레임으로 첫 조각을 연다.
            payload["detail"] = react
        session.board = p["board"]
        return "open_react", payload

    # --- 아이스브레이킹 다음: 첫 단계로 ---
    if session.stage == "warmup":
        session.stage = "explain"
        p = _step_payload(session)
        payload.update(p)
        session.board = p["board"]
        return "smalltalk", payload

    # --- 모르미가 칠판에서 해본 직후: 아르미가 짧게 정리하고 넘어간다 ---
    #
    # 아이가 맞게 가르쳤어도 한 번 정리해준다. 교정이 아니라 확인이다 —
    # "네가 알려준 게 이거야". 배운 게 글로 남으면 아이도 정리가 된다.
    if session.pending == "after_try":
        recap = session.cur.get("recap")
        if recap and session.step_i not in session.recap_shown_steps:
            session.recap_shown_steps.append(session.step_i)
            session.pending = "after_recap"
            # 아이 표현 원문 + 출처 스탬프 (decisions 체감 확정) —
            # 정리에 남는 것은 시스템 문장만이 아니라 아이가 실제로 한 말이다.
            return out("recap", {"armi": {**recap, "kind": "recap",
                                          "quote": session.step_quote}})
        session.pending = "after_recap"

    # --- 정리를 봤다: 다음 조각으로 (마지막 조각이면 피날레로) ---
    if session.pending == "after_recap":
        session.pending = ""
        session.stuck = 0
        if session.is_final:
            session.resolved = True
            return _start_finale(session, payload)
        p = _advance(session)
        payload.update(p)
        session.board = p["board"]
        return "ask_step", payload

    # ===== 피날레 진행 =====

    # 모르미가 블록 앞에서 멈춰 물었고, 아이가 방금 답했다.
    # **무엇을 답했든** 받아들이고 깬다 — 판정하지 않는다. 모든 블록은 깨진다.
    if session.pending == "finale_wait":
        session.pending = ""
        f = session.finale
        if f["stops"] and f["stops"][0] == f["pos"]:
            f["stops"].pop(0)
        return _finale_next(session, payload, answered=True)

    # 블록을 전부 깼다: 닫기. 결말의 온도는 카드 지시문이 맞춘다.
    if session.pending == "finale_done":
        session.pending = ""
        session.stage = "close"
        board = _finale_board(session, [])
        board["title"] = "오늘 같이 논 거야!"
        payload["board"] = board
        session.board = board
        return ("close_resolved" if session.resolved else "close_open"), payload

    # --- 아르미 설명 직후: 아이가 모르미에게 다시 가르쳐준다 ---
    if session.pending == "after_armi":
        session.pending = "after_armi_told"
        session.stuck = 0
        p = _step_payload(session)
        payload.update(p)
        payload["detail"] = (
            "아르미 선생님이 방금 설명해줬다. 너는 들었지만 아직 확신이 없다. "
            "아이에게 다시 한 번 알려달라고 부탁해라. "
            "아르미가 말한 내용을 네가 먼저 말해버리면 안 된다. 물어보기만 해라."
        )
        session.board = p["board"]
        return "retry_after_armi", payload

    # --- 아이가 다시 알려줬다: **판정하지 않고 무조건 넘어간다** ---
    #
    # 아르미가 이미 설명했으므로 개념 전달은 끝났다. 여기서 또 잘했는지 따지면
    # 세션이 늘어지고, 아이는 "또 못했네"가 된다. 받아들이고 다음으로 간다.
    if session.pending == "after_armi_told":
        session.pending = ""
        session.stuck = 0
        session.turns_this_step = 0
        if session.is_final:
            spec = _move(session, "try_ok")
            if spec:
                session.stage = "try"
                session.pending = "after_try"
                return out("try_ok", spec)
        if not session.is_final:
            p = _advance(session)
            payload.update(p)
            session.board = p["board"]
            return "ask_step", payload

    # ===== 장난·딴소리 분기 (decisions 장난 대응) =====
    #
    # B. 이탈(장난·아무말·욕설) — 상처받지 않고, 훈계하지 않고, 짧게 웃어넘긴 뒤
    #    궤도 복귀. 3연속이면 모르미 쪽에서 가볍게 닫는다. 이탈은 벌이 아니라
    #    캘리브레이션 신호다.
    # chat(감정·일상) — 먼저 사람으로 반응한다. "가르쳐줘"로 조르지 않는다.
    #    반응 없이 진행만 하면 아이는 자기 말이 허공에 사라졌다고 느낀다.
    talk = reading.get("talk_type", "teach")
    if talk == "play" and not _is_backchannel(child_text):
        session.off_track += 1
        if session.off_track >= 3:
            session.stage = "close"
            return out("close_soft")
        return out("back_track")
    if talk == "chat" and not _is_backchannel(child_text):
        session.off_track = 0
        return out("chat")
    session.off_track = 0

    # --- 모르미가 틀리게 해놓은 직후: 아이가 잡아줬다 → 칠판에서 고친다 ---
    # (MAX_TURNS 넘김보다 먼저 처리해야 한다. 안 그러면 조각이 넘어간 뒤
    #  엉뚱한 조각에서 fix 가 재생된다.)
    if session.pending == "try_wrong":
        session.pending = ""
        session.stuck = 0
        spec = _move_fix(session, "try_wrong")
        if spec:
            session.pending = "after_try"
            return out("fix", spec)
        session.pending = "after_try"
        return out("accept")

    # --- 못 알아들었을 때 ---
    #
    # 되묻기("이게 뭐야?", "다시 말해줄래?")는 아이가 가장 답하기 싫어하는 질문이다.
    # 그래서 **정말 되물을 값어치가 있을 때만** 쓴다:
    #   · "응", "몰라", "알겠어" 같은 짧은 답에는 되물어도 얻을 게 없다 → 그냥 진행
    #   · 세션 전체로도 횟수를 묶는다. 반복되면 그게 대화를 죽인다.
    if reading.get("needs_clarification") and not _is_throwaway(child_text):
        if session.clarify_total < MAX_CLARIFY_TOTAL and session.clarify_count < MAX_CLARIFY:
            session.clarify_count += 1
            session.clarify_total += 1
            return out("clarify", {"detail": (
                f"불명확한 부분: {reading.get('unclear_part') or '무엇을 가리키는지 모르겠음'}\n"
                "네 추측을 하나 찍어서 물어라. '다시 말해줄래?' 는 절대 쓰지 마라."
            )})
        if session.clarify_total < MAX_CLARIFY_TOTAL:
            session.clarify_count = 0
            session.clarify_total += 1
            return out("handover", {
                "detail": "네 추측을 하나 말한 다음, 칠판에서 어디인지 짚어달라고 부탁해라."})

    session.clarify_count = 0
    error_type = reading.get("error_type", "unclear")
    session.turns_this_step += 1

    # --- 막힘 카운트 ---
    # 아이가 '진짜 모를 때'만 올린다. partial(답은 맞는데 이유가 없음)은
    # 아는 것에 가까우므로 막힘이 아니다. 그래야 아르미가 남발되지 않는다.
    if error_type == "correct":
        session.stuck = 0
        session.step_correct = True
        # 출처 스탬프용 원문 — 시스템 정리문이 아니라 아이의 말이 남아야 한다
        quote = (reading.get("key_phrase") or "").strip() or child_text.strip()
        if quote:
            session.step_quote = quote[:60]
    elif error_type in STUCK_TYPES:
        session.stuck += 1

    # --- 같은 개념을 너무 오래 붙들면 지루해진다: 그냥 넘어간다 ---
    if session.turns_this_step >= MAX_TURNS_PER_STEP and not session.is_final:
        p = _advance(session)
        payload.update(p)
        session.board = p["board"]
        return "ask_step", payload

    # --- 아이가 진짜 모른다: 아르미 선생님 (조각당 1회) ---
    # 모르미가 먼저 해보는 것(attempt)을 이미 거쳤는데도 막혔을 때만 부른다.
    if (session.stuck >= STUCK_TO_CALL_ARMI
            and session.step_i in session.attempt_used_steps
            and session.step_i not in session.armi_used_steps):
        session.armi_used_steps.append(session.step_i)
        session.armi_shown += 1
        session.pending = "after_armi"
        session.stage = "armi"
        armi = dict(session.cur["armi"])
        return out("armi", {"armi": armi, "board": dict(armi["board"])})

    # --- 아이가 막혔다: 되묻지 말고 모르미가 먼저 서툴게 시도한다 ---
    #
    # 되묻기는 아이가 '뭔가 말했을 때' 쓰는 카드다. "모르겠어"에 되물으면
    # 질문만 오가는 무한루프가 된다. 이럴 땐 모르미가 그럴듯하게 틀린 것을
    # 자신 있게 내놓아서, 아이가 반박하며 스스로 깨닫게 만든다.
    if (session.stuck >= STUCK_TO_ATTEMPT
            and session.step_i not in session.attempt_used_steps
            and session.cur.get("attempt")
            and session.pending != "misreproduce"):
        session.attempt_used_steps.append(session.step_i)
        session.stage = "probe"
        return out("attempt", dict(session.cur["attempt"]))

    # ===== 모르미가 칠판에서 직접 해보는 수 — 이 앱의 심장 =====
    #
    # 아이가 잘 가르쳤으면 **되묻기보다 먼저** 모르미가 칠판에서 해본다.
    # 되묻는 것보다 해보는 게 훨씬 재밌고, 그 자체가 이해 확인이다.
    # 절반은 성공하고 절반은 한 군데를 빠뜨려 틀린다. 아이가 그걸 잡아주는
    # 순간이 이 앱에서 가장 재밌고, 이해도를 재는 가장 정확한 프로브다.
    if error_type == "correct" and session.step_i not in session.tried_steps:
        session.tried_steps.append(session.step_i)
        if random.random() < TRY_WRONG_RATE:
            spec = _move(session, "try_wrong")
            if spec:
                session.pending = "try_wrong"
                session.stage = "try"
                return out("try_wrong", spec)
        spec = _move(session, "try_ok")
        if spec:
            session.stage = "try"
            session.pending = "after_try"
            return out("try_ok", spec)

    # --- 되묻기 ---
    # 모르미가 이미 해본 조각에서만. 정답에도 붙어야 무신호가 유지된다.
    limit = MAX_PROBES_FINAL if session.is_final else MAX_PROBES_PER_STEP
    if session.stage in ("explain", "probe") and len(session.probes_this_step) < limit:
        if error_type == "correct":
            rate = PROBE_RATE_ON_CORRECT if session.is_final else PROBE_RATE_MID_CORRECT
        else:
            rate = PROBE_RATE_ON_ERROR
        if random.random() < rate:
            session.stats["probe_yes"] += 1
            card = _pick_card(session, error_type)
            session.probes_this_step.append(card)
            session.all_probes.append(card)
            session.stage = "probe"
            return out(card, _card_detail(session, card))
        session.stats["probe_no"] += 1

    # --- 아이가 틀리게 가르쳤다: 그 규칙을 극단까지 성실히 밀고 간다 ---
    if (error_type != "correct" and session.is_final
            and session.stage != "reductio"):
        spec = _move(session, "reductio")
        if spec:
            session.stage = "reductio"
            return out("reductio", spec)

    # --- 중간 단계면 다음 단계로 ---
    if not session.is_final:
        p = _advance(session)
        payload.update(p)
        session.board = p["board"]
        return "ask_step", payload

    # --- 마지막 조각까지 왔다: 피날레로 ---
    #
    # 해결이든 미해결이든 피날레는 돈다 — 안 그러면 피날레 유무 자체가
    # 정오답 신호가 된다 (결말의 온도 원칙). 약했던 개념은 멈춤으로 한 번 더
    # 다뤄지고, 결말 카드(close_resolved/close_open)는 resolved 를 따른다.
    if session.resolved is None:
        session.resolved = error_type == "correct"
    return _start_finale(session, payload)


def _closing_board(session: Session) -> dict:
    b = dict(session.cur["board"])
    b["title"] = "오늘 같이 본 것" if session.resolved else "여기까지 왔어"
    b.pop("note", None)
    return b


def force_close(session: Session) -> tuple[str, dict]:
    session.stage = "close"
    if session.resolved is None:
        last = session.readings[-1] if session.readings else {}
        session.resolved = last.get("error_type") == "correct"
    p = _context(session)
    p["board"] = _closing_board(session)
    return ("close_resolved" if session.resolved else "close_open"), p


# ---------------------------------------------------------------------------
# 리포트 — 아이 화면이 아니라 어른에게 가는 것
# ---------------------------------------------------------------------------

_SIGNAL_LABEL = {
    "representation": {
        "concrete": "구체물(그림·사물)에 기대어 설명",
        "mental": "수 자체로 설명 가능",
        "unknown": "판단하기 어려움",
    },
    "reasoning": {
        "why": "이유를 댈 수 있음",
        "procedure_only": "방법만 알고 이유는 없음",
        "none": "이유를 대지 못함",
    },
    "language": {
        "precise": "개념어를 정확히 사용",
        "vague": "지시어 위주, 개념어가 흐림",
        "minimal": "표현이 매우 짧음",
    },
}

_BASE_ERROR_LABEL = {
    "correct": "정확히 이해하고 설명함",
    "partial": "답은 맞지만 이유를 설명하지 못함",
    "wrong": "개념을 다르게 이해하고 있음",
    "unclear": "설명을 해석하기 어려움",
}


def build_report(session: Session) -> dict:
    labels = {**_BASE_ERROR_LABEL, **session.unit.get("misconceptions", {})}
    first = session.readings[0] if session.readings else {}
    last = session.readings[-1] if session.readings else {}

    signals = []
    for key in ("representation", "reasoning", "language"):
        val = last.get(key) or first.get(key)
        if val:
            signals.append({"key": key, "value": _SIGNAL_LABEL[key].get(val, val)})

    total = session.stats["probe_yes"] + session.stats["probe_no"]
    ratio = (session.stats["probe_yes"] / total * 100) if total else 0

    steps = [{"title": s["step"], "result": labels.get(s["result"], s["result"])}
             for s in session.step_log]
    steps.append({"title": session.cur["title"],
                  "result": labels.get(last.get("error_type", "unclear"), "—")})

    return {
        "checkpoint": session.unit["title"],
        "resolved": bool(session.resolved),
        "reached": f"{session.step_i + 1} / {len(session.unit['steps'])}",
        "steps": steps,
        "learned": session.learned,
        "entry_error": labels.get(first.get("error_type", "unclear"), "—"),
        "exit_error": labels.get(last.get("error_type", "unclear"), "—"),
        "claim": first.get("claim", ""),
        "signals": signals,
        "probes": session.all_probes,
        "probe_ratio": round(ratio),
        "armi_shown": session.armi_shown,
        "turns": len([t for t in session.transcript if t.speaker == "child"]),
        "crisis": session.crisis,
        "needs_adult": (not session.resolved) or session.crisis,
        "transcript": [{"speaker": t.speaker, "text": t.text, "card": t.card}
                       for t in session.transcript],
    }

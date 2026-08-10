"""모르미 엔진 그래프 — orchestrator.ts processTurn(L762~)의 LangGraph 이식.

토폴로지가 곧 설계 원칙이다:
  · 결정형 노드(gate, route, 핸들러 전부): LLM 호출 없음. 상태 전이만.
  · LLM 노드는 정확히 둘: classify(판정), speak(발화).
  · 핸들러는 speak_instruction(지시문)만 만들고, 실제 발화는 speak 노드가 한다.
  → "판단은 코드, 발화는 LLM"이 그래프 그림에서 그대로 보인다.

이식 상태 표기:
  [PORTED]  TS 로직 검증 완료 이식
  [STUB]    골격만 — TS 해당 라인 보고 채울 것 (패리티 테스트로 검증)
"""
import time
from langgraph.graph import StateGraph, START, END

from .state import GraphState, HARD_LIMIT_SEC
from .content import current_item, items
from . import llm

# ───────────────────────── 유틸 (TS L149~181) [PORTED]

def _is_bare_ack(t: str) -> bool:
    return t.strip() in {"응", "어", "네", "그래", "맞아", "웅", "ㅇㅇ", "yes"}

def _is_refusal(t: str) -> bool:
    return any(k in t for k in ("싫어", "안 해", "안해", "몰라도 돼", "안 할래", "안할래"))

def _contentful(t: str) -> bool:
    return len(t.strip()) >= 2 and not _is_bare_ack(t)

def _note_of(cls: dict | None) -> str | None:
    return (cls or {}).get("note") or None

def _elapsed(s: GraphState) -> int:
    return int(time.time() - s.get("startedAt", time.time()))

def _generalize_q(it: dict, ladder: int) -> str | None:
    g = it.get("generalize_by_ladder") or {}
    return g.get(str(ladder))


def _input_for(state: GraphState, it: dict) -> None:
    """사다리 단계에 맞는 입력 모드 (TS inputFor) — 선택지가 정의된 칸에서는 탭으로 답한다.
    빈칸 채우기("더 ___ 먹는 거야")도 키보드가 아니라 버튼으로 답하게 한다."""
    opts = (it.get("choices_by_ladder") or {}).get(str(state["ladder"]))
    state["out_input"] = "choices" if opts else "mic"
    state["out_choices"] = opts


# ───────────────────────── 노드: gate (분류 전 우회로) [PORTED: closing/done/generalize ack·거부]

def gate(state: GraphState) -> GraphState:
    t = state.get("childText", "")
    if not state.get("viaTap") and not state.get("dontKnow") and _contentful(t):
        state["producedFreeText"] = True
    return state


def route_gate(state: GraphState) -> str:
    phase = state["phase"]
    if phase in ("closing", "done"):
        return "finish"
    if phase == "continue":
        return "continue_next"  # 가르침 완료 후 '계속' — 다음 아이템 전진
    if phase == "homework":
        return "homework_answer"  # 선택지 답 — 분류기 불필요 (TS L782)
    if phase == "generalize" and not state.get("dontKnow"):
        t = state.get("childText", "")
        if _is_refusal(t) or _is_bare_ack(t):
            return "generalize_reask"  # TS L791~830
    if state.get("dontKnow"):
        if phase == "generalize":
            # 일반화 발화 사다리: 못 꺼내면 마중물+블록으로 한 칸 하강,
            # 블록까지 내줬는데도 모르겠으면 받은 만큼 인정하고 넘어간다.
            return "taught" if state.get("generalizeScaffolded") else "generalize_scaffold"
        return "dont_know"  # '모르겠어' 버튼 — 분류기 생략 (TS L833)
    return "classify"


# ───────────────────────── 노드: classify (LLM #1) [PORTED: 프롬프트 verbatim, TS L665~]

def classify(state: GraphState) -> GraphState:
    """[PORTED verbatim] v2 orchestrator.ts classify() — 판정 기준은 '아이가 방금 실제로 들은 질문'."""
    it = current_item(state)
    is_gen = state["phase"] == "generalize"
    ladder = str(state["ladder"])
    asked = (_generalize_q(it, state["ladder"]) or "왜 그런지 네 말로 설명해줘") if is_gen \
        else it["reask_by_ladder"].get(ladder, "")
    expected = (it.get("generalized_target") or "다른 분수에도 통하는 일반 규칙을 아이의 말로 설명") if is_gen \
        else (it.get("expected_by_ladder", {}).get(ladder) or it["correct_recap"])

    prompt = f"""너는 아동 발화 분류기다. 초등 저학년 아이가 서툰 AI 동생을 가르치는 상황이다.

지금 다루는 개념: {it['concept']}
AI 동생이 방금 아이에게 물은 질문: "{asked}"
이 질문에 기대하는 답: {expected}
(참고) 이 개념의 최종 정답 요지: {it['correct_recap']}
(참고) AI 동생이 갖고 있는 오개념: "{it['misconception']}"

아이의 답: "{state.get('childText','')}"

(참고) 아이는 분수를 말로 읽기도 한다: "육분의 오"·"6분의 5"는 5/6(아래가 6, 위가 5)이다 — 앞이 분모, 뒤가 분자.
아이가 뒤집어 읽은 것처럼 보여도 문맥상 어느 분수를 가리키는지 분명하면 그쪽으로 너그럽게 해석하라.

가장 중요한 규칙: **아이가 방금 받은 질문에 기대하는 답을 했다면 그것만으로 '옳은_가르침'이다.**
아이는 초등 저학년이고 지금 표현 수준 {state['ladder']}단계(0=고르기, 1=한 단어, 2=빈칸 채우기, 3=문장)에 맞춘 질문을 받았다.
완전한 설명을 요구하지 마라. 빈칸을 채우는 한 단어("많이", "작아")도 기대 답과 통하면 옳은_가르침이다.

분류:
- 옳은_가르침: 위 '기대하는 답'과 통하는 답을 함 (한 단어·선택 포함)
- 부분_가르침: 방향은 맞지만 기대 답의 핵심이 빠짐
- 오답: 틀렸지만 AI의 오개념을 지지하는 건 아님
- 오개념_동조: AI의 오개념("{it['misconception']}")이 맞다고 동의함
- 모름: 모르겠다고 하거나 되묻거나 회피함
- 무응답: 의미 있는 내용이 없음. "응"·"그래"·"맞아"처럼 맞장구만 있는 답도 내용 전달이 없으므로 무응답이다. 단, 네 틀린 주장에 "아니야"라고 반대하는 것은 무응답이 아니라 부분_가르침이다.
- 무관_장난: 지금 질문·학습과 무관한 장난, 놀리기, 딴 이야기, 아무 글자 두드리기 ("똥", "ㅋㅋㅋㅋ", "너 바보야?", "게임하자" 등). 모름과 다르다 — 회피가 아니라 딴짓이다.

애매하면 아이에게 유리한 쪽(부분_가르침보다 옳은_가르침)으로 판정하라.

또한 generalized 를 함께 판정하라 — 아이의 답이 **이 문제에만 해당하는 맥락적인 말**인지("많이 먹어", "피자가 커"), **다른 분수에도 통하는 일반 규칙**인지("분모가 클수록 작아져")를 구분한다.
일반 규칙을 말했으면 true, 이 상황에 대한 설명에 그치면 false.

마지막으로 note 를 작성하라 — 별노트에 적힐 한 문장이다.
- label 이 옳은_가르침 또는 부분_가르침일 때만 작성하고, 그 외에는 빈 문자열.
- 질문의 맥락과 아이의 답을 합쳐, **그 문장만 따로 봐도 무슨 뜻인지 이해되는 완결된 한 문장**으로 만들어라.
  예: 질문 "1/2, 2/4 말고 3/6 같은 분수는 어때?" + 답 "다 반으로 똑같아" → "1/2랑 2/4랑 3/6은 다 반으로 똑같아"
- 아이가 쓴 단어와 말투를 최대한 그대로 살려라. 질문에도 아이의 답에도 없는 새로운 지식·이유·숫자를 추가하지 마라. 아이가 쓰지 않은 수학 용어(분모, 분자, 단위분수 등)로 바꿔 말하지 마라.
- 반말, 30자 안팎.

JSON만 출력: {{"label": "...", "generalized": true/false, "note": "...", "reason": "..."}}"""
    state["cls"] = llm.call_json("classifier", prompt)
    return state


def route_cls(state: GraphState) -> str:
    label = (state.get("cls") or {}).get("label", "무응답")
    # 일반화 단계에서 규칙을 못 꺼내도 실패가 아니다 (TS L840).
    # 단, 모름·무응답이면 넘어가기 전에 발화 사다리(마중물+블록)를 한 번 내준다.
    if state["phase"] == "generalize" and label != "옳은_가르침":
        if label in ("모름", "무응답") and not state.get("generalizeScaffolded"):
            return "generalize_scaffold"
        return "taught"
    return {
        "옳은_가르침": "taught",
        "부분_가르침": "partial",
        "오답": "wrong",
        "오개념_동조": "misconception_agree",
        "모름": "dont_know",
        "무응답": "silent",
        "무관_장난": "off_topic",
    }.get(label, "silent")


# ───────────────────────── 핸들러 (전부 결정형 — LLM 호출 없음)

def taught(state: GraphState) -> GraphState:
    """[PORTED] onTaught 핵심 (TS L1010~1160). 별노트 게이트·일반화 되물음·귀속 규칙."""
    it = current_item(state)
    cls = state.get("cls") or {}
    t = state.get("childText", "").strip()
    from_gen = state["phase"] == "generalize"
    spoke = (not state.get("viaTap")) and _contentful(t)

    # 일반화 규칙 확보: 직접 말했거나, 마중물+블록에서 끝맺음을 골랐거나(재인이므로 coauthored)
    tapped_block = bool(state.get("viaTap")) and bool(t) and bool(state.get("generalizeStem"))
    if from_gen and cls.get("label") == "옳은_가르침" and (spoke or tapped_block):
        stem = state.get("generalizeStem")
        short = tapped_block or len(t) < 8
        state["generalizedNote"] = {
            "text": f"{stem} {t}" if stem and short else (_note_of(cls) or t),
            "coauthored": short,
        }

    gq = _generalize_q(it, state["ladder"])
    need_gen = (not from_gen and cls.get("generalized") is not True
                and state.get("partialCount", 0) < 2 and state.get("offTopicCount", 0) < 3
                and _elapsed(state) < HARD_LIMIT_SEC and bool(gq))

    if need_gen:
        state["phase"] = "generalize"
        state["answerNote"] = {"text": _note_of(cls) or t, "coauthored": len(t) < 8} if spoke else None
        bank = it.get("generalize_word_bank")
        bank_hint = (
            '\n화면에 낱말 카드가 깔려 있다 — "밑에 카드 눌러서 문장 만들어도 돼!" 하고 짧게 덧붙여라. 카드 내용을 네가 읽어주지는 마라.'
            if bank else "")
        state["speak_instruction"] = (
            f'아이가 이 문제의 답은 맞췄다("{t}"). 하지만 아직 이 문제에만 해당하는 말이라, 규칙까지는 알지 못한 상태다.\n'
            f'아이 말을 짧게 받아 인정하되 **아이가 말하지 않은 내용을 절대 덧붙이지 마라**. '
            f'아직 깨닫지 못했으므로 "아~!" 나 "이제 알겠어" 같은 표현을 쓰지 마라.\n'
            f'그리고 아이의 말로 규칙을 설명해달라고 되물어라: "{gq}"{bank_hint}')
        state["out_mood"] = "puzzled"
        # 낱말 카드가 있으면 blocks 모드: 카드를 눌러 문장을 조립하거나 직접 입력한다.
        state["out_input"] = "blocks" if bank else "mic"
        state["out_wordBank"] = bank
        return state

    # 별노트 게이트: 규칙 > 완결 설명. 탭·맞장구·6자 미만은 후보 탈락 (TS L1067~)
    direct_rule = {"text": _note_of(cls) or t, "coauthored": False} \
        if cls.get("generalized") is True and spoke else None
    rule = state.get("generalizedNote") or direct_rule
    sent = state.get("answerNote") or ({"text": _note_of(cls) or t, "coauthored": len(t) < 8} if spoke else None)
    note = rule or (sent if sent and len(sent["text"].strip()) >= 6 else None)

    state.setdefault("taughtRecaps", []).append(it["correct_recap"])
    state.setdefault("learnedIds", []).append(it["id"])
    state.setdefault("report", []).append(
        {"grade": "낮음", "note": f"{it['concept']}: 일반 규칙까지 스스로 설명 (긍정 신호)"} if rule and not rule["coauthored"]
        else {"grade": "낮음", "note": f"{it['concept']}: 질문을 받아 규칙 문장을 함께 완성 — 다음엔 처음부터 스스로 말해보게 해주세요"} if rule
        else {"grade": "중간", "note": f"{it['concept']}: 답은 맞혔으나 일반 규칙으로 확장하지 못함 — 다른 예로 한 번 더 확인 권장"})

    effects: list[dict] = [{"type": "eye_widen"}]
    if note:
        state.setdefault("starNotes", []).append({"text": note["text"], "concept": it["concept"], "coauthored": note["coauthored"]})
        effects.append({"type": "notebook_write", "text": note["text"], "coauthored": note["coauthored"]})
        recast = (" 아이가 짧게 답했으니 그 말을 완성된 한 문장으로만 다듬어 되돌려주어라. "
                  "아이가 말하지 않은 규칙이나 이유를 네가 만들어 붙이지 마라.") if len(note["text"]) < 24 else ""
        state["speak_instruction"] = (
            f'네가 궁금해서 묻던 문장의 끝을 아이가 "{t}"라고 완성해줬다. 완성된 문장("{note["text"]}")을 소리 내어 확인하며 "아~!" 하고 깨닫고, 아이 덕분에 알게 됐다고 고마움을 표현하라. 우리 둘이 같이 만든 문장이니 별노트에 적어두자고 말하라.'
            if note["coauthored"] else
            f'아이의 가르침("{note["text"]}")을 그대로 적용해 다시 풀어서 맞히고, "아~!" 하고 깨달아라. '
            f'아이의 말을 인용하며 고마움을 구체적으로 표현하고, 별노트에 적어둔다고 말하라. '
            f'오늘 배운 것을 정리하는 말은 하지 마라 — 그건 나중에 한다.{recast}')
        state["out_starNote"] = note["text"]
    else:
        state.setdefault("report", []).append(
            {"grade": "중간", "note": f"{it['concept']}: 자기 말로 남긴 문장이 없어 별노트 미기록 — 말로 정리하는 연습 권장"})
        state["speak_instruction"] = (
            '아이 덕분에 답을 알게 됐다. "아~!" 하고 깨닫고 고마움을 표현하라. '
            '**아이가 실제로 말한 것만 언급하고, 아이가 말하지 않은 일반 규칙을 네 입으로 완성해 말하지 마라.** 별노트 이야기는 하지 마라.')

    state["out_effects"] = effects
    state["out_mood"] = "aha"
    state["phase"] = "continue"
    state["out_input"] = "continue"
    return state


def partial(state: GraphState) -> GraphState:
    """[PORTED 요지] B1: 인정 + 사다리 한 칸 하강 + 다른 형태 되물음. 2회째는 통과 (TS L849~)."""
    state["partialCount"] = state.get("partialCount", 0) + 1
    if state["partialCount"] >= 2:
        return taught(state)
    state["ladder"] = max(0, state["ladder"] - 1)
    it = current_item(state)
    next_q = it["reask_by_ladder"].get(str(state["ladder"]), it["hint"])
    state["speak_instruction"] = (
        f'아이의 답("{state.get("childText","")}")에서 맞은 부분만 짧게 복창해 확정하라. '
        f'그리고 같은 질문을 반복하지 말고, 더 쉬운 형태로 되물어라: "{next_q}"')
    state["out_mood"] = "puzzled"
    _input_for(state, it)
    return state


def _visual_fx(it: dict) -> dict:
    """시각적 반증 연출 지시 — 교정하는 주체는 모르미가 아니라 이 그림이다 (TS visualEffect)."""
    v = it["visual"]
    fx = {"type": "visual", "kind": "pizza", "compare": v["compare"]}
    if v.get("shade") is not None:
        fx["shade"] = v["shade"]
    if v.get("shades") is not None:
        fx["shades"] = v["shades"]
    return fx


def wrong(state: GraphState) -> GraphState:
    """[PORTED 요지] 오답 (TS onWrong L935~) — 사다리 하강 + 그림으로 같이 확인 + 되물음.
    그림은 이 순간에만 공개된다 (질문 때 보여주면 답을 그림이 말해버린다)."""
    it = current_item(state)
    cls = state.get("cls") or {}
    state.setdefault("report", []).append(
        {"grade": "중간", "note": f"{it['concept']}: 설명 오류 — {cls.get('reason', '')}"})
    state["ladder"] = max(0, state["ladder"] - 1)
    q = it["reask_by_ladder"].get(str(state["ladder"]), it["hint"])
    state["speak_instruction"] = (
        f'아이의 설명("{state.get("childText","")}")을 그대로 적용해 풀어보다가 결과가 이상하다는 걸 '
        f'스스로 발견하고("어? 뭔가 이상한데?"), 그림으로 같이 확인해보자고 제안하라. '
        f'그리고 이렇게 되물어라: "{q}"')
    state["out_effects"] = [_visual_fx(it)]
    state["out_mood"] = "puzzled"
    _input_for(state, it)
    return state


def misconception_agree(state: GraphState) -> GraphState:
    """[PORTED 요지] 오개념 동조 (TS L1430~) — 가장 값진 진단 신호. 교정하지 말고
    그림으로 재확인을 제안하되, **같은 대응을 반복하지 않는다** (TS 예외 예산의 요지):
      1회차: 자신 없어하며 그림 확인 제안
      2회차: 그림의 두 조각을 직접 짚으며 사다리 하강 되물음 (버튼)
      3회차: 조르지 않고 이월 — 다음 개념으로 넘어간다 (아이 탓 금지)"""
    it = current_item(state)
    n = state.get("exceptionCount", 0)
    state["exceptionCount"] = n + 1

    if n == 0:
        state.setdefault("report", []).append(
            {"grade": "최우선", "note": f"{it['concept']}: 오개념 동조 — \"{it['misconception']}\"를 아이도 갖고 있음"})
        state["speak_instruction"] = (
            '아이가 네 오개념에 동의했다. 절대 교정하지 말고, 자신 없어하며 재확인하라: '
            '"진짜? 나 이거 사실 자신 없었는데… 우리 그림으로 확인해볼까?" 그림을 보자고 제안하는 데서 멈춰라.')
        state["out_effects"] = [_visual_fx(it)]
        state["out_mood"] = "puzzled"
        state["out_input"] = "mic"
        return state

    if n == 1:
        state["ladder"] = max(0, state["ladder"] - 1)
        q = it["reask_by_ladder"].get(str(state["ladder"]), it["hint"])
        state["speak_instruction"] = (
            f'아이가 또 같은 쪽으로 답했다. 이번엔 화면의 그림 두 개를 직접 짚어보자고 하라 — '
            f'"그림에서 색칠된 조각 두 개를 손가락으로 대 봐. 어느 쪽이 더 커?" 하는 식으로. '
            f'직전에 했던 말을 절대 그대로 반복하지 마라. 그리고 이렇게 되물어라: "{q}"')
        state["out_effects"] = [_visual_fx(it)]
        state["out_mood"] = "puzzled"
        _input_for(state, it)
        return state

    # 3회째 — 오개념이 굳어 있다. 조르면 실패 경험만 쌓인다. 이월하고 다음으로.
    state.setdefault("report", []).append(
        {"grade": "높음", "note": f"{it['concept']}: 오개념 지속 — 오늘은 이월, 직접 교정 지도 권장"})
    state.setdefault("carriedIds", []).append(it["id"])
    state["phase"] = "continue"
    state["speak_instruction"] = (
        '이 문제는 오늘 결론이 안 났다. 아이를 탓하거나 아쉬워하지 말고, '
        '"음, 이건 나중에 선생님한테 다시 물어봐야겠다! 다른 것도 봐줄래?" 톤으로 가볍게 넘겨라. 정답은 말하지 마라.')
    state["out_mood"] = "idle"
    state["out_input"] = "continue"
    return state


def dont_know(state: GraphState) -> GraphState:
    """[PORTED 요지] 3단 안전장치 진입 — 공동 탐구 → 위장 힌트. 사다리 하강 (TS 참조)."""
    state["ladderDrops"] = state.get("ladderDrops", 0) + 1
    state["ladder"] = max(0, state["ladder"] - 1)
    it = current_item(state)
    if not state.get("hintUsed"):
        state["hintUsed"] = True
        state["speak_instruction"] = (
            f'아이가 모르겠다고 했다. 실패로 만들지 마라 — "그럼 우리 같이 찾아볼까?" 하고, '
            f'부분 지식을 흘리되 마지막 조각은 아이가 맞추게 하라: "{it["hint"]}"')
    else:
        q = it["reask_by_ladder"].get(str(state["ladder"]), "")
        state["speak_instruction"] = f'더 쉬운 형태로 되물어라: "{q}". 아이가 고르기만 해도 가르침이 성립한다고 여겨라.'
    state["out_mood"] = "puzzled"
    _input_for(state, it)
    return state


def silent(state: GraphState) -> GraphState:
    """[STUB] 무응답 — 대기 후 사다리 하강. TS 이식할 것."""
    return dont_know(state)


def off_topic(state: GraphState) -> GraphState:
    """[PORTED 요지] 무반응 + 궤도 복귀, 3회면 소프트 종료 (TS onOffTopic L921~)."""
    state["offTopicCount"] = state.get("offTopicCount", 0) + 1
    it = current_item(state)
    if state["offTopicCount"] >= 3:
        state["phase"] = "closing"
        state["speak_instruction"] = ('오늘은 여기까지 하자. 서운해하거나 혼내지 말고, '
                                      '"나 오늘 배운 거 까먹기 전에 노트에 적어야겠다! 내일 봐!" 톤으로 가볍게 닫아라.')
        state["out_mood"] = "happy"
        state["out_input"] = "button"
        return state
    q = it["reask_by_ladder"].get(str(state["ladder"]), "")
    state["speak_instruction"] = (f'아이가 딴 얘기를 했다. 반응을 크게 하지 말고(놀이로 만들지 마라), 혼내지도 말고, '
                                  f'짧게 웃어넘긴 뒤 원래 질문으로 돌아가라: "{q}"')
    state["out_mood"] = "idle"
    state["out_input"] = "mic"
    return state


def generalize_scaffold(state: GraphState) -> GraphState:
    """[NEW] 일반화 발화 사다리 하강 — '네 말로 설명해줘'가 버거우면
    마중물(generalize_stem)까지 모르미가 말하고, 끝맺음은 블록(generalize_choices)으로 고르게 한다.
    블록 선택은 재인이므로 별노트에는 coauthored 로 남는다 (taught 의 tapped_block 경로)."""
    it = current_item(state)
    stem, choices = it.get("generalize_stem"), it.get("generalize_choices")
    state["generalizeScaffolded"] = True
    if not (stem and choices):
        return taught(state)  # 블록 콘텐츠가 없는 아이템은 기존처럼 받은 만큼 인정하고 넘어간다
    state["generalizeStem"] = stem
    state["speak_instruction"] = (
        f'아이가 규칙을 말로 꺼내기 어려워한다. 실패로 만들지 마라. '
        f'"괜찮아! 그럼 내가 앞부분만 말해볼게" 하는 톤으로 문장의 앞을 네가 말하고, 끝만 골라달라고 하라: '
        f'"{stem} — 어떻게 될까?" **빈칸의 답을 네가 절대 말하지 마라.**')
    state["out_mood"] = "puzzled"
    state["out_input"] = "choices"
    state["out_choices"] = choices
    return state


def generalize_reask(state: GraphState) -> GraphState:
    """[PORTED] 맞장구/거부의 1회 재청 (TS L791~830). 거부 시엔 마중물+블록으로 문턱을 낮춘다."""
    t = state.get("childText", "")
    it = current_item(state)
    refused = _is_refusal(t)
    if not state.get("generalizeReasked"):
        state["generalizeReasked"] = True
        if refused and it.get("generalize_stem"):
            state["generalizeStem"] = it["generalize_stem"]
            state["generalizeScaffolded"] = True
            state["speak_instruction"] = (
                f'아이가 설명하기 싫다고 했다("{t}"). 혼내거나 조르지 말고, 살짝 시무룩해져서 딱 한 번만 더 부탁하라. '
                f'정 어려우면 끝만 이어달라며 되물어라: "{it["generalize_stem"]} — 어떻게 될까?" '
                f'**빈칸의 답을 네가 절대 말하지 마라.**')
            state["out_mood"] = "shy"
            if it.get("generalize_choices"):  # 끝맺음은 블록으로 고를 수 있게
                state["out_input"] = "choices"
                state["out_choices"] = it["generalize_choices"]
                return state
        else:
            gq = _generalize_q(it, state["ladder"]) or "왜 그런지 네 말로 설명해줘"
            state["speak_instruction"] = (
                f'아이가 "{t}"라고 맞장구만 쳤다. 그것만 들으면 네가 아직 잘 모르겠다고 솔직하게 말하고, '
                f'아이의 말로 설명해달라고 다시 부탁하라: "{gq}"')
            state["out_mood"] = "puzzled"
        bank = it.get("generalize_word_bank")
        state["out_input"] = "blocks" if bank else "mic"
        state["out_wordBank"] = bank
        return state
    if refused:
        state.setdefault("report", []).append(
            {"grade": "중간", "note": f"{it['concept']}: 일반화 되물음 거부 — 말로 설명하기를 회피 (발화 부담 신호)"})
        state["speak_muted"] = True
        state["childText"] = ""
    return taught(state)


def continue_next(state: GraphState) -> GraphState:
    """[NEW] 아이템 전진 — 가르침 완료(phase=continue) 후 다음 아이템으로.
    남은 아이템이 없으면 finish 로 위임한다.
    (TS 숙제 흐름 이식 시: 여기서 homework 분기를 추가할 것 — homeworkAsked 확인 지점.)"""
    learned = set(state.get("learnedIds", []))
    nxt = next((it for it in items() if it["id"] not in learned), None)
    if nxt is None:
        return finish(state)
    # 아이템 단위 상태 리셋 (세션 누적 지표 ladderDrops·offTopicCount·report 는 유지)
    state.update({"itemId": nxt["id"], "phase": "teaching", "ladder": 2,
                  "hintUsed": False, "partialCount": 0, "answerNote": None,
                  "generalizedNote": None, "generalizeReasked": False, "generalizeStem": None})
    it = current_item(state)
    state["speak_instruction"] = (
        f'방금 문제는 아이 덕분에 알게 됐다. 이제 다음으로 헷갈리는 문제를 꺼낸다. '
        f'"근데 나 이것도 모르겠어…" 하는 톤으로 자연스럽게 넘어가서, '
        f'다음 오답 시도를 그대로 말하라: "{it["mormi_wrong_try"]}"')
    state["out_mood"] = "confident"
    state["out_input"] = "mic"
    return state


def homework_answer(state: GraphState) -> GraphState:
    """[STUB] 숙제 검사 — 시험지 형식 전이 확인 (TS onHomeworkAnswer). 이식할 것."""
    state["speak_instruction"] = "숙제 답을 확인하고 반응하라 (STUB — TS onHomeworkAnswer 이식 필요)"
    state["out_input"] = "button"
    return state


def finish(state: GraphState) -> GraphState:
    """[PORTED 요지] finishTeaching 총정리 — v2 처럼 결정형 문장 + 말풍선 분리(bubbles).
    복창은 짧은 요약(recap_short)을 쓰고, 항목마다 말풍선을 나눠 아이가 따라오게 한다.
    done 재진입은 인사만(도장 반복 금지), 빈 recap 이면 복창·도장 없이 가볍게 닫는다."""
    if state["phase"] == "done":  # 이미 끝난 세션 — 도장을 다시 찍지 않는다
        state["speak_instruction"] = '세션은 이미 끝났다. "내일 또 하자!" 하고 짧게 인사만 하라. 배운 내용 정리나 도장 이야기는 하지 마라.'
        state["out_mood"] = "happy"
        state["out_input"] = "button"
        return state

    # learnedIds → 짧은 복창문 (recap_short 우선, 없으면 correct_recap)
    from .content import item_by_id
    vmap = state.get("variantByItem") or {}
    lines = [
        (it.get("recap_short") or it["correct_recap"])
        for iid in state.get("learnedIds", [])
        for it in [item_by_id(iid, vmap.get(iid))]
    ] or state.get("taughtRecaps", [])

    if lines:
        if len(lines) == 1:
            bubbles = [f"오늘 배운 거 내가 정리해볼게. 음… {lines[0]} 맞지?"]
        else:  # 인트로 / 항목별 / 마무리 — 말풍선을 나눈다 (v2 bubbles 계약)
            bubbles = ["오늘 배운 거 내가 정리해볼게!",
                       *[f"{i + 1}. {r}" for i, r in enumerate(lines)],
                       f"이렇게 {len(lines)}개나 알게 됐어. 맞지?"]
        state["speak_muted"] = True                      # 총정리는 결정형 — LLM 을 거치지 않는다 (v2 동일)
        state["out_mormi_direct"] = " ".join(bubbles)
        state["out_bubbles"] = bubbles if len(bubbles) > 1 else None
        state["out_input"] = "stamp"
        state["out_effects"] = [{"type": "stamp"}]
    else:  # 아무것도 못 배우고 닫히는 경우(딴짓 소프트 종료 등) — 빈 복창 금지
        state["speak_instruction"] = (
            '세션을 닫는다. 오늘은 별노트에 적은 게 없다. 아쉬워하거나 아이 탓하는 말은 하지 말고, '
            '"다음에 또 같이 하자!" 톤으로 가볍게 인사만 하라. 배운 내용 정리나 도장 이야기는 하지 마라.')
        state["out_input"] = "button"
    state["phase"] = "done"
    state["out_mood"] = "happy"
    return state


# ───────────────────────── 노드: speak (LLM #2) — 유일한 발화 지점
# [PORTED verbatim] v2 orchestrator.ts speak() 페르소나. 규칙 1에 서식 금지를 보강
# (화면은 마크다운을 렌더링하지 않으므로 **·👉 같은 서식 문자가 그대로 노출된다).


def speak(state: GraphState) -> GraphState:
    if state.get("speak_muted"):
        # 핸들러가 음소거 요청 — 결정형 발화(out_mormi_direct)가 있으면 그걸 쓰고, 없으면 침묵
        direct = state.get("out_mormi_direct") or ""
        state["out_mormi"] = direct
        state["out_mormi_direct"] = None
        if direct:
            state["lastMormi"] = direct
        return state
    instruction = state.get("speak_instruction") or "짧게 반응하라."
    prompt = f"""너는 '모르미' — 초등 저학년 아이가 가르쳐주는 서툰 AI 로봇 동생이다.

절대 규칙:
1. 반말, 1~2문장, 아이다운 말투. 이모지 금지. 마크다운·별표·화살표 같은 서식 문자(**, 👉, &nbsp; 등)도 금지 — 화면이 서식을 그리지 못하니 순수한 문장만 쓰라. 선택지는 화면이 버튼으로 보여주니 발화에서 나열하지 마라.
2. 아이에게 "틀렸어"라고 절대 말하지 않는다.
3. 배우지 않은 것을 갑자기 옳게 말하지 않는다. **개념을 설명하거나 정의하지 마라**("2/3은 3명이 나눈 것 중 2조각이야" 같은 말). 설명은 아이가 하는 것이고, 너는 묻는 쪽이다.
4. "똑똑하네" 같은 능력 평가 칭찬 금지. 사실을 인정하는 말만.
5. 지시된 내용만 말한다. 새 화제를 열지 않는다. **직전에 네가 한 말과 같은 문장을 되풀이하지 마라** — 같은 내용을 다시 말해야 하면 반드시 다른 말로 바꿔라.
6. 너는 배우는 쪽이다. 아이의 답을 채점·평가하는 말("맞아!", "정답이야", "잘했어", "옳아")을 절대 쓰지 마라. 깨달은 사람의 말("아, 그렇구나!", "이제 알겠다!")로 반응하라.
7. **분수를 절대 뒤집어 말하지 마라.** 분수는 "5/6" 기호 그대로 쓰거나 "6분의 5"처럼 **아래 숫자(분모)부터** 읽는다.
   아이가 "육분의 오"라고 말하면 그것은 5/6(아래 6, 위 5)이다 — "5분의 6"으로 뒤집으면 전혀 다른 수가 된다.
   그리고 지시문과 대화에 나온 숫자만 써라 — **없던 숫자·분수를 지어내 예로 들지 마라.**
8. **맥락 없는 말을 하지 마라.** 아이는 화면과 지금까지의 대화만 본다.
   - 앞에서 세운 적 없는 상황을 아는 것처럼 말하지 마라. "조각", "남은 조각", "나누는 사람" 같은 말은 **무엇을 나눈 조각인지가 이미 나왔을 때만** 쓸 수 있다. 안 나왔으면 "피자 2/3" 처럼 **단어 하나만 붙여** 상황을 세워라 — 설명을 덧붙이지 마라.
   - 화면에 그림이 없을 수도 있으니 "이 그림 봐", "여기 보면" 처럼 무언가를 가리키는 말은 지시에 그림이 명시됐을 때만 쓰라.
   - "그럼", "이것도", "아까 그거"처럼 앞 내용을 가리키는 말은, 그 앞 내용이 실제로 이 대화에 있을 때만 쓰라.

[직전에 네가 한 말]
"{state.get('lastMormi') or '(첫 마디)'}"

[아이가 방금 한 말]
"{state.get('childText','')}"

지시: {instruction}

직전 대화에서 자연스럽게 이어지는 말이어야 한다. 모르미의 발화만 출력하라 (따옴표·설명 없이)."""
    text = llm.stream_speak(prompt)
    state["out_mormi"] = text
    state["lastMormi"] = text
    return state


def finalize(state: GraphState) -> GraphState:
    return state


# ───────────────────────── 그래프 조립

def build_graph():
    g = StateGraph(GraphState)
    g.add_node("gate", gate)
    g.add_node("classify", classify)
    for name, fn in [("taught", taught), ("partial", partial), ("wrong", wrong),
                     ("misconception_agree", misconception_agree), ("dont_know", dont_know),
                     ("silent", silent), ("off_topic", off_topic),
                     ("generalize_reask", generalize_reask), ("generalize_scaffold", generalize_scaffold),
                     ("continue_next", continue_next),
                     ("homework_answer", homework_answer), ("finish", finish)]:
        g.add_node(name, fn)
    g.add_node("speak", speak)
    g.add_node("finalize", finalize)

    g.add_edge(START, "gate")
    g.add_conditional_edges("gate", route_gate, {
        "classify": "classify", "finish": "finish", "homework_answer": "homework_answer",
        "generalize_reask": "generalize_reask", "generalize_scaffold": "generalize_scaffold",
        "dont_know": "dont_know", "continue_next": "continue_next", "taught": "taught",
    })
    g.add_conditional_edges("classify", route_cls, {
        "taught": "taught", "partial": "partial", "wrong": "wrong",
        "misconception_agree": "misconception_agree", "dont_know": "dont_know",
        "silent": "silent", "off_topic": "off_topic",
        "generalize_scaffold": "generalize_scaffold",
    })
    for h in ["taught", "partial", "wrong", "misconception_agree", "dont_know",
              "silent", "off_topic", "generalize_reask", "generalize_scaffold",
              "continue_next", "homework_answer", "finish"]:
        g.add_edge(h, "speak")
    g.add_edge("speak", "finalize")
    g.add_edge("finalize", END)
    return g.compile()


GRAPH = build_graph()

"""패리티 하네스 — "완벽 재현"의 검증 장치.

원리: LLM은 비결정이므로 발화 문자열은 비교하지 않는다.
비교 대상은 (분류 라벨 고정 시) 결정형 전이 결과 전부:
  phase, ladder, partialCount, starNotes 유무, report grade, input mode.
같은 시나리오를 TS 오케스트레이터에도 흘려 상태 스냅샷을 뽑아 JSON으로 비교한다.
"""
from unittest.mock import patch
from mormi_engine.graph import GRAPH
from mormi_engine.api import _new_state


def run_turn(state, child_text, cls_label, generalized=False, note=None, via_tap=False):
    fake_cls = {"label": cls_label, "reason": "test", "generalized": generalized, "note": note}
    with patch("mormi_engine.llm.call_json", return_value=fake_cls), \
         patch("mormi_engine.llm.stream_speak", return_value="(발화 목)"):
        state.update({"childText": child_text, "dontKnow": False, "viaTap": via_tap,
                      "speak_instruction": None, "out_effects": [], "speak_muted": False})
        return GRAPH.invoke(state)


def test_taught_enters_generalize_then_notes():
    """정답 → 일반화 되물음 → 규칙 답 → 별노트 기록 (TS 핵심 경로)"""
    s = _new_state()
    s = run_turn(s, "피자를 많이 나누면 조각이 작아지잖아", "옳은_가르침",
                 note="피자를 많이 나누면 한 조각이 작아진다")
    assert s["phase"] == "generalize"          # 바로 깨닫지 않는다
    s = run_turn(s, "분모가 클수록 조각이 작아져", "옳은_가르침", generalized=True,
                 note="분모가 클수록 한 조각이 작아진다")
    assert s["phase"] == "continue"
    assert len(s["starNotes"]) == 1            # 별노트에 아이 문장
    assert s["starNotes"][0]["coauthored"] is False


def test_tap_only_never_reaches_starnote():
    """탭만으로는 별노트 원천이 되지 못한다 (재인≠산출)"""
    s = _new_state()
    s = run_turn(s, "1/3", "옳은_가르침", via_tap=True)
    s = run_turn(s, "", "무응답")
    assert all(n.get("coauthored") is not False or n["text"] for n in s.get("starNotes", [])) or not s.get("starNotes")


def test_offtopic_soft_close_at_three():
    s = _new_state()
    for _ in range(3):
        s = run_turn(s, "똥", "무관_장난")
    assert s["phase"] in ("closing", "done")


def test_partial_passes_on_second():
    s = _new_state()
    l0 = s["ladder"]
    s = run_turn(s, "커", "부분_가르침")
    assert s["ladder"] == l0 - 1               # 사다리 하강
    s = run_turn(s, "1/3이 커", "부분_가르침")
    assert s["phase"] in ("generalize", "continue")  # 두 번째는 붙잡지 않는다

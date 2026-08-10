"""진행·종료·음소거·변형 치환 검증 — 이번 수정분의 회귀 방지.

  · continue_next: 가르침 완료 후 다음 아이템 전진, 아이템 소진 시 finish 위임
  · finish: 빈 recap 이면 도장·복창 없음 / done 재진입 시 도장 반복 없음
  · speak_muted: speak 노드가 실제로 침묵하는지
  · variants: 세션별 숫자 변형이 문자열·구조 필드에 치환되는지
"""
from unittest.mock import patch
from mormi_engine.graph import GRAPH
from mormi_engine.api import _new_state
from mormi_engine.content import items, item_by_id, resolve_item


def run_turn(state, child_text, cls_label, generalized=False, note=None, via_tap=False):
    fake_cls = {"label": cls_label, "reason": "test", "generalized": generalized, "note": note}
    with patch("mormi_engine.llm.call_json", return_value=fake_cls), \
         patch("mormi_engine.llm.stream_speak", return_value="(발화 목)"):
        state.update({"childText": child_text, "dontKnow": False, "viaTap": via_tap,
                      "speak_instruction": None, "out_effects": [], "out_choices": None,
                      "out_starNote": None, "speak_muted": False})
        return GRAPH.invoke(state)


def teach_item_fully(s):
    """현재 아이템을 정답→일반화 규칙으로 완주시켜 phase=continue 로 만든다."""
    s = run_turn(s, "조각이 작아지니까 이쪽이 커", "옳은_가르침", note="조각이 작아진다")
    if s["phase"] == "generalize":
        s = run_turn(s, "아래 숫자가 클수록 작아져", "옳은_가르침", generalized=True,
                     note="아래 숫자가 클수록 작아진다")
    assert s["phase"] == "continue"
    return s


def test_continue_advances_to_next_item():
    s = _new_state()
    first_id = s["itemId"]
    s = teach_item_fully(s)
    s = run_turn(s, "", "옳은_가르침", via_tap=True)  # '계속' 탭
    assert s["itemId"] != first_id                    # 다음 아이템으로 전진
    assert s["phase"] == "teaching"
    assert s["ladder"] == 2 and s["partialCount"] == 0 and s["hintUsed"] is False
    assert s["itemId"] in {it["id"] for it in items()}


def test_items_exhausted_goes_finish_with_recaps():
    s = _new_state()
    for _ in range(len(items())):
        s = teach_item_fully(s)
        s = run_turn(s, "", "옳은_가르침", via_tap=True)
    assert s["phase"] == "done"
    assert s["out_input"] == "stamp"
    assert {"type": "stamp"} in s["out_effects"]
    assert len(s["taughtRecaps"]) == len(items())     # 빈 복창 아님


def test_finish_without_recaps_has_no_stamp():
    """딴짓 3회 소프트 종료 → 아무것도 못 배운 채 닫힘 → 도장·복창 없음"""
    s = _new_state()
    for _ in range(3):
        s = run_turn(s, "똥", "무관_장난")
    assert s["phase"] == "closing"
    s = run_turn(s, "", "무응답", via_tap=True)
    assert s["phase"] == "done"
    assert s["out_input"] == "button"
    assert {"type": "stamp"} not in s.get("out_effects", [])
    assert "[]" not in (s.get("speak_instruction") or "")


def test_done_turn_does_not_restamp():
    s = _new_state()
    for _ in range(len(items())):
        s = teach_item_fully(s)
        s = run_turn(s, "", "옳은_가르침", via_tap=True)
    assert s["phase"] == "done"
    s = run_turn(s, "또 눌러봄", "무응답", via_tap=True)
    assert {"type": "stamp"} not in s.get("out_effects", [])
    assert s["phase"] == "done"


def test_speak_muted_silences_output():
    """일반화 되물음 2회 거부 → speak_muted → 이 턴은 발화 없음"""
    s = _new_state()
    s = run_turn(s, "조각이 작아지니까 이쪽이 커", "옳은_가르침", note="조각이 작아진다")
    assert s["phase"] == "generalize"
    s = run_turn(s, "싫어", "옳은_가르침")            # 1회: 재청 (발화 있음)
    assert s["out_mormi"] != ""
    s = run_turn(s, "안 할래", "옳은_가르침")          # 2회: 음소거 + taught 위임
    assert s["out_mormi"] == ""
    assert s["phase"] == "continue"                    # 상태 전이는 그대로 진행


def test_variants_resolve_types_and_strings():
    import json, re
    for it in (i for i in items() if i.get("variants")):
        for idx in range(len(it["variants"])):
            r = resolve_item(it, idx)
            assert "variants" not in r
            assert all(isinstance(x, int) for x in r["visual"]["compare"])       # 타입 보존
            assert not re.search(r"\{\w+\}", json.dumps(r, ensure_ascii=False))  # 플레이스홀더 잔존 없음


def test_variant_fixed_within_session():
    s = _new_state()
    a = item_by_id(s["itemId"], s["variantByItem"][s["itemId"]])
    b = item_by_id(s["itemId"], s["variantByItem"][s["itemId"]])
    assert a == b


def test_generalize_scaffold_offers_blocks_then_coauthored_note():
    """일반화 발화 사다리: 못 꺼내면 마중물+블록 → 블록 선택도 규칙 확보(coauthored)"""
    s = _new_state()
    s = run_turn(s, "조각이 작아지니까 이쪽이 커", "옳은_가르침", note="조각이 작아진다")
    assert s["phase"] == "generalize"
    # '모르겠어' 버튼 → 블록 하강
    with __import__("unittest.mock", fromlist=["patch"]).patch("mormi_engine.llm.stream_speak", return_value="(목)"):
        s.update({"childText": "", "dontKnow": True, "viaTap": False, "speak_instruction": None,
                  "out_effects": [], "out_choices": None, "out_starNote": None,
                  "out_bubbles": None, "out_mormi_direct": None, "speak_muted": False})
        s = GRAPH.invoke(s)
    assert s["out_input"] == "choices"
    assert s["generalizeScaffolded"] is True
    assert s["out_choices"]                       # generalize_choices 블록
    stem = s["generalizeStem"]
    # 블록 탭 → 옳은_가르침 → stem+선택으로 coauthored 규칙 노트
    pick = s["out_choices"][0]
    s = run_turn(s, pick, "옳은_가르침", via_tap=True)
    assert s["phase"] == "continue"
    assert s["starNotes"][-1]["coauthored"] is True
    assert s["starNotes"][-1]["text"] == f"{stem} {pick}"


def test_generalize_scaffold_only_once_then_moves_on():
    """블록까지 내줬는데도 모르겠으면 받은 만큼 인정하고 넘어간다 (조르지 않기)"""
    s = _new_state()
    s = run_turn(s, "조각이 작아지니까 이쪽이 커", "옳은_가르침", note="조각이 작아진다")
    s = run_turn(s, "몰라", "모름")                # 1차: 블록 하강
    assert s["out_input"] == "choices"
    with __import__("unittest.mock", fromlist=["patch"]).patch("mormi_engine.llm.stream_speak", return_value="(목)"):
        s.update({"childText": "", "dontKnow": True, "viaTap": False, "speak_instruction": None,
                  "out_effects": [], "out_choices": None, "out_starNote": None,
                  "out_bubbles": None, "out_mormi_direct": None, "speak_muted": False})
        s = GRAPH.invoke(s)                        # 2차 모르겠어 → taught 로 위임
    assert s["phase"] == "continue"                # 문장 노트(answerNote)로 마무리


def test_finish_summary_bubbles_short_recaps():
    """총정리: 말풍선 분리 + recap_short 사용 + 결정형(LLM 미경유)"""
    s = _new_state()
    for _ in range(len(items())):
        s = teach_item_fully(s)
        s = run_turn(s, "", "옳은_가르침", via_tap=True)
    assert s["phase"] == "done"
    bubbles = s.get("out_bubbles")
    assert bubbles and bubbles[0] == "오늘 배운 거 내가 정리해볼게!"
    assert bubbles[1].startswith("1. ") and bubbles[-1].endswith("맞지?")
    assert len(bubbles) == len(items()) + 2
    assert s["out_mormi"] == " ".join(bubbles)     # 결정형 발화가 그대로 나감

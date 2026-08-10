# -*- coding: utf-8 -*-
"""카페 시나리오 검증 (CAFE_TODO 6절).

  · variants 파생값 정합성 — 합계·거스름돈·짧은 줄을 다시 검산
  · 스테이지 해금 순서
  · 판정 (정답/오답/자유문장 숫자추출/관대한 입력)
  · 2회 실패 사다리 + 3회째 정답 노출 없이 통과
  · 예산 초과 재선택
  · 안전망 3회 소프트 종료
  · 지시문에 모르미 완성 대사가 섞이지 않았는지 (발화 하드코딩 금지 원칙)

발화는 목(mock)으로 대체한다 — 여기서 검증하는 건 전이와 산수이지 문장이 아니다.
"""
import json
import itertools
import re

import pytest

from mormi_engine import cafe, llm, store
from mormi_engine.api import CafeTurnIn


PROMPTS: list[str] = []


@pytest.fixture(autouse=True)
def mock_speak(monkeypatch):
    """LLM 을 끄고 결정형 전이만 검증한다. 화자에게 간 지시문은 모아 두고 따로 검사한다."""
    PROMPTS.clear()

    def _fake(prompt: str) -> str:
        PROMPTS.append(prompt)
        return "(목 발화)"

    monkeypatch.setattr(llm, "MOCK", True)
    monkeypatch.setattr(llm, "stream_speak", _fake)
    monkeypatch.setattr(llm, "call_json", lambda role, prompt: {"flag": False, "kind": "none"})


def _standalone(n, text) -> bool:
    """숫자 n 이 다른 수의 일부가 아니라 독립된 수로 등장하는가."""
    return re.search(rf"(?<!\d){n}(?!\d)", text) is not None


@pytest.fixture
def st():
    """변형을 0번으로 고정한 결정적 세션."""
    s = cafe.new_state("tester")
    s["variantByStage"] = {k: 0 for k in s["variantByStage"]}
    s["_childText"] = ""
    return s


def v(stage_id, idx=0):
    return cafe.stage_by_id(stage_id)["variants"][idx]


def enter(s, sid):
    s, _ = cafe.turn(s, {"stage": sid})          # 맵 → 도입
    s, out = cafe.turn(s, {"viaTap": True})      # 도입 → 첫 비트
    return s, out


# ───────────────────────── 콘텐츠 정합성

def test_variants_derived_values_are_consistent():
    """파생값은 전부 사전 계산이다 — 여기서 독립적으로 다시 계산해 맞는지 본다."""
    for stage in cafe.stages():
        for i, var in enumerate(stage["variants"]):
            where = f"{stage['id']}[{i}]"
            if "left" in var:
                assert var["shorter"] == ("left" if var["left"] < var["right"] else "right"), where
                assert var["fewer"] == min(var["left"], var["right"]), where
                assert var["more"] == max(var["left"], var["right"]), where
                assert var["left"] != var["right"], f"{where}: 두 줄 인원이 같으면 답이 없다"
                assert 1 <= var["left"] <= 5 and 1 <= var["right"] <= 5, where
            if "total" in var and "a" in var:
                assert var["total"] == var["a"] + var["b"], where
                assert len(var["items_a"]) == var["a"] and len(var["items_b"]) == var["b"], where
            if "sums" in var:
                for item in var["board"]:
                    assert var["sums"][item["id"]] == var["mormi_price"] + item["price"], where
                assert var["over_budget"] == [i2 for i2, sm in var["sums"].items() if sm > var["allowance"]], where
                assert var["affordable"] == [i2 for i2, sm in var["sums"].items() if sm <= var["allowance"]], where
                # 막다른 변형 금지: 예산 초과 경로도, 살 수 있는 선택도 반드시 있어야 한다
                assert var["over_budget"], f"{where}: 예산 초과 선택지가 없어 재선택 경로가 죽는다"
                assert len(var["affordable"]) >= 2, f"{where}: 살 수 있는 선택이 2개 미만"
            if "change" in var:
                assert var["change"] == var["allowance"] - var["price"], where
                assert var["change"] > 0, where


def test_pay_and_remix_variants_offer_six_mixed_items_and_precomputed_orders():
    """여러 메뉴 선택의 모든 산수 결과는 콘텐츠 variant에 미리 들어 있어야 한다."""
    for stage_id in ("pay", "remix"):
        for index, var in enumerate(cafe.stage_by_id(stage_id)["variants"]):
            where = f"{stage_id}[{index}]"
            board = var["board"]
            assert len(board) == 6, where
            assert len({item["id"] for item in board}) == 6, where
            assert sum(item["category"] == "drink" for item in board) >= 3, where
            assert sum(item["category"] == "dessert" for item in board) >= 2, where
            assert var["mormi_pick"] in {item["id"] for item in board}, where

            selectable = [item for item in board if item["id"] != var["mormi_pick"]]
            expected_keys = {
                "+".join(sorted(item["id"] for item in combo))
                for count in range(1, 4)
                for combo in itertools.combinations(selectable, count)
            }
            assert set(var["orders"]) == expected_keys, where
            for key, order in var["orders"].items():
                ids = key.split("+")
                assert order["user_picks"] == ids, where
                assert 2 <= len(order["items"]) <= 4, where
                assert order["items"][0]["id"] == var["mormi_pick"], where
                assert order["total"] == sum(item["price"] for item in order["items"]), where
                assert order["change"] == var["allowance"] - order["total"], where
                assert order["over_budget"] == (order["total"] > var["allowance"]), where

            for count in range(1, 4):
                assert any(
                    len(order["user_picks"]) == count and not order["over_budget"]
                    for order in var["orders"].values()
                ), f"{where}: {count}개 선택 가능한 주문이 없다"


def test_change_variants_use_precomputed_multi_item_orders():
    for index, var in enumerate(cafe.stage_by_id("change")["variants"]):
        where = f"change[{index}]"
        assert 2 <= len(var["order_items"]) <= 4, where
        assert var["total"] == sum(item["price"] for item in var["order_items"]), where
        assert var["change"] == var["allowance"] - var["total"], where
        assert var["change"] >= 0, where


def test_no_placeholders_left_after_resolve(st):
    """{key} 가 남으면 아이 화면에 중괄호가 그대로 노출된다."""
    for stage in cafe.stages():
        st["stageId"] = stage["id"]
        variant = stage["variants"][0]
        if variant.get("orders"):
            order = next(o for o in variant["orders"].values() if not o["over_budget"])
            st["picked"] = {"user_picks": order["user_picks"], "order_items": order["items"],
                            "order_key": "+".join(order["user_picks"]),
                            "_sum": order["total"], "_change": order["change"]}
        else:
            st["picked"] = {}
        resolved = cafe._resolve(stage, st, stage)
        blob = json.dumps({k: x for k, x in resolved.items() if k != "variants"}, ensure_ascii=False)
        assert not re.search(r"\{\w+\}", blob), f"{stage['id']}: 치환 안 된 자리표시자"


def test_content_has_no_hardcoded_mormi_lines():
    """발화 생성 원칙: 콘텐츠에 모르미가 그대로 읽을 완성 대사가 있으면 안 된다.
    지시문은 '~하라'로 끝나는 명령이어야 하고, 따옴표로 묶인 대사가 없어야 한다."""
    for stage in cafe.stages():
        parts = [stage["intro"], stage["outro"]]
        for b in stage["beats"]:
            parts += [b.get("ask"), b.get("aha"), b.get("over_budget")]
            parts += list(b.get("ladder") or [])
        for p in parts:
            if not p:
                continue
            goal = p.get("goal", "")
            assert goal.strip(), f"{stage['id']}: 빈 지시문 — 화자가 할 일을 모른다"
            # 따옴표가 있으면 십중팔구 '이렇게 말하라'는 대사 지정이다 — 그게 하드코딩이다.
            assert '"' not in goal and "'" not in goal, f"{stage['id']}: 지시문에 대사가 인용됨 — {goal[:40]}"


# ───────────────────────── 해금 순서

def test_only_first_stage_unlocked_at_start(st):
    assert st["unlocked"] == ["line"]
    assert len(cafe.stages()) == 5


def test_locked_stage_is_refused(st):
    s, out = cafe.turn(st, {"stage": "change"})   # 4번은 아직 잠겨 있다
    assert s["stageId"] is None
    assert out["input"] == "stage_select"


def test_clearing_stage_unlocks_the_next(st):
    s, _ = enter(st, "line")
    var = v("line")
    s, _ = cafe.turn(s, {"numbers": [var["left"], var["right"]]})   # 세기 정답
    s, _ = cafe.turn(s, {"viaTap": True})                            # 아하 → 다음 비트
    s, _ = cafe.turn(s, {"choice": "왼쪽 줄" if var["shorter"] == "left" else "오른쪽 줄"})
    s, out = cafe.turn(s, {"viaTap": True})                          # 아하 → 마무리
    assert "line" in s["cleared"]
    assert "count" in s["unlocked"]
    assert out["clearedStage"] == "line"
    assert {"type": "stamp", "stage": "line"} in out["effects"]


# ───────────────────────── 판정

def test_correct_pair_advances_and_counts_help(st):
    s, out = enter(st, "line")
    assert out["input"] == "numpad2"
    var = v("line")
    s, out = cafe.turn(s, {"numbers": [var["left"], var["right"]]})
    assert s["helpCount"] == 1
    assert {"type": "aha"} in out["effects"]


def test_wrong_pair_does_not_advance(st):
    s, _ = enter(st, "line")
    before = s["beatIdx"]
    s, out = cafe.turn(s, {"numbers": [9, 9]})
    assert s["beatIdx"] == before
    assert s["helpCount"] == 0
    assert s["ladder"] == 1


def test_free_text_numbers_are_extracted(st):
    """맞춤법이 약해도 숫자는 읽어준다 — '왼쪽에 3명 오른쪽에 5명이야'."""
    s, _ = enter(st, "line")
    var = v("line")
    s, _ = cafe.turn(s, {"text": f'왼쪽에 {var["left"]}명 오른쪽엔 {var["right"]}명이야'})
    assert s["helpCount"] == 1


def test_free_text_side_word_is_accepted(st):
    """선택 비트에서 버튼 대신 '왼쪽이 짧아' 같은 문장도 받는다."""
    s, _ = enter(st, "line")
    var = v("line")
    s, _ = cafe.turn(s, {"numbers": [var["left"], var["right"]]})
    s, _ = cafe.turn(s, {"viaTap": True})
    s, _ = cafe.turn(s, {"text": f'{var["shorter_ko"]}이 더 짧으니까 거기 서'})
    assert s["helpCount"] == 2, "버튼 없이 문장으로 골라도 가르침이 성립해야 한다"
    assert s["phase"] == "outro"


# ───────────────────────── 사다리

def test_ladder_descends_then_passes_without_revealing(st):
    s, _ = enter(st, "line")
    s, out1 = cafe.turn(s, {"numbers": [9, 9]})      # 1회 오답 → 힌트
    assert s["ladder"] == 1 and out1["ladder"] == 1
    s, out2 = cafe.turn(s, {"numbers": [8, 8]})      # 2회 오답 → 번호 뱃지
    assert s["ladder"] == 2
    assert out2["view"]["badges"] == "all"
    before = s["beatIdx"]
    PROMPTS.clear()
    s, _ = cafe.turn(s, {"numbers": [7, 7]})         # 3회째 → 정답 노출 없이 통과
    assert s["beatIdx"] == before + 1, "3회째엔 다음으로 넘어가야 한다"
    assert s["helpCount"] == 0, "못 맞혔으므로 도움 횟수는 오르지 않는다"
    assert any(e["event"] == "passed_without_answer" for e in s["log"])
    # 목 발화는 내용이 없으므로, 화자에게 간 '지시문'이 정답을 금지하는지로 검증한다.
    # 페르소나 규칙이 번호로 매겨져 있어(1. 2. 3.) 프롬프트 전체를 보면 오탐이 난다 — 지시부만 본다.
    body = PROMPTS[-1].split("지시:", 1)[-1]
    assert "정답을 절대 말하지 마라" in body
    var = v("line")
    assert not _standalone(var["left"], body), "통과 지시문에 정답 숫자가 새어 있다"
    assert not _standalone(var["right"], body)


def test_question_instructions_never_leak_the_answer(st):
    """질문·사다리 지시문에 이번 비트의 기대 답이 들어가면 모르미가 답을 먼저 말해버린다."""
    checks = [("line", 0, "left"), ("line", 0, "right"), ("change", 0, "change")]
    for sid, vi, key in checks:
        s = cafe.new_state("t")
        s["variantByStage"] = {k: 0 for k in s["variantByStage"]}
        s["unlocked"] = [x["id"] for x in cafe.stages()]
        s["_childText"] = ""
        answer = v(sid, vi)[key]
        PROMPTS.clear()
        s, _ = enter(s, sid)                       # 질문 지시문
        s, _ = cafe.turn(s, {"number": -1, "numbers": [-1, -1]})   # 오답 → 사다리 1
        s, _ = cafe.turn(s, {"number": -2, "numbers": [-2, -2]})   # 오답 → 사다리 2
        for p in PROMPTS:
            body = p.split("지시:", 1)[-1]
            assert not _standalone(answer, body), f"{sid}/{key}: 지시문에 정답 {answer} 노출"


def test_dont_know_steps_the_ladder_not_a_wrong_answer(st):
    s, _ = enter(st, "line")
    s, _ = cafe.turn(s, {"dontKnow": True})
    assert s["ladder"] == 1
    assert any(e["event"] == "ladder" and e.get("gave_up") for e in s["log"])


# ───────────────────────── 예산 초과 재선택

def _open_pay(st):
    st["unlocked"] = ["line", "count", "pay"]
    return enter(st, "pay")


def _valid_order(var, count=1):
    return next(
        order for order in var["orders"].values()
        if len(order["user_picks"]) == count and not order["over_budget"]
    )


def test_multi_pick_accepts_one_to_three_unique_menu_ids(st):
    for count in range(1, 4):
        fresh = cafe.new_state(f"multi-{count}")
        fresh["variantByStage"] = {key: 0 for key in fresh["variantByStage"]}
        fresh["unlocked"] = ["line", "count", "pay"]
        fresh, out = enter(fresh, "pay")
        var = v("pay")
        order = _valid_order(var, count)
        assert out["input"] == "menu_multi"
        fresh, _ = cafe.turn(fresh, {"picks": order["user_picks"], "viaTap": True})
        assert fresh["picked"]["user_picks"] == order["user_picks"]
        assert fresh["picked"]["order_items"] == order["items"]
        assert fresh["picked"]["_sum"] == order["total"]
        assert fresh["picked"]["_change"] == order["change"]


def test_cafe_turn_api_preserves_multi_pick_payload():
    body = CafeTurnIn(sessionId="s", picks=["cookie", "americano"], viaTap=True)
    assert body.model_dump()["picks"] == ["cookie", "americano"]


def test_free_text_clears_input_before_send_replaces_the_dom():
    from pathlib import Path
    source = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "index.html").read_text(encoding="utf-8")
    start = source.index("function addFreeText")
    end = source.index("/* ───────── 스테이지 맵", start)
    block = source[start:end]
    assert block.index('input.value=""') < block.index("send({text:t})")


def test_pos_price_uses_a_bounded_front_facing_panel():
    from pathlib import Path
    css = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "cafe-scenes.css").read_text(encoding="utf-8")
    rule = re.search(r"\.cafe-pos-price\{([^}]+)\}", css).group(1)
    assert "right:15%" in rule
    assert "width:22%" in rule
    assert "white-space:nowrap" in rule
    assert "overflow:hidden" in rule
    assert "font-size:clamp(15px,4.8vw,20px)" in rule
    assert "background:#fffaf0" in rule


@pytest.mark.parametrize("picks", [[], ["missing"], ["cookie", "cookie"], ["a", "b", "c", "d"]])
def test_multi_pick_rejects_invalid_selection_without_advancing(st, picks):
    s, _ = _open_pay(st)
    beat_before = s["beatIdx"]
    s, out = cafe.turn(s, {"picks": picks, "viaTap": True})
    assert s["beatIdx"] == beat_before
    assert s["picked"] == {}
    assert out["input"] == "menu_multi"


def test_over_budget_multi_pick_preserves_selection_without_penalty(st):
    s, _ = _open_pay(st)
    var = v("pay")
    order = next(order for order in var["orders"].values() if order["over_budget"])
    s, out = cafe.turn(s, {"picks": order["user_picks"], "viaTap": True})
    assert {"type": "over_budget"} in out["effects"]
    assert out["input"] == "menu_multi"
    assert out["view"]["selected"] == order["user_picks"]
    assert s["picked"]["user_picks"] == order["user_picks"]
    assert s["attempts"] == 0
    assert s["ladder"] == 0
    assert s["helpCount"] == 0


def test_over_budget_forces_repick(st):
    s, out = _open_pay(st)
    assert out["input"] == "menu_multi"
    var = v("pay")
    order = next(o for o in var["orders"].values() if o["over_budget"])
    s, out = cafe.turn(s, {"picks": order["user_picks"], "viaTap": True})
    assert {"type": "over_budget"} in out["effects"]
    assert out["input"] == "menu_multi", "다시 고르는 화면으로 돌아와야 한다"
    assert s["picked"]["user_picks"] == order["user_picks"]
    assert any(e["event"] == "over_budget" for e in s["log"])


def test_affordable_pick_completes_the_stage(st):
    s, _ = _open_pay(st)
    var = v("pay")
    order = _valid_order(var)
    s, _ = cafe.turn(s, {"picks": order["user_picks"], "viaTap": True})
    s, out = cafe.turn(s, {"number": order["total"]})
    assert {"type": "aha"} in out["effects"]
    s, out = cafe.turn(s, {"viaTap": True})
    assert "pay" in s["cleared"]


def test_sum_uses_precomputed_value_not_runtime_math(st):
    """합계는 변형에 미리 구워둔 sums[고른것] 이어야 한다."""
    s, _ = _open_pay(st)
    var = v("pay")
    order = _valid_order(var, 3)
    s, _ = cafe.turn(s, {"picks": order["user_picks"], "viaTap": True})
    assert s["picked"]["_sum"] == order["total"]


# ───────────────────────── 거스름돈

def test_change_stage_judges_subtraction(st):
    st["unlocked"] = ["line", "count", "pay", "change"]
    s, out = enter(st, "change")
    var = v("change")
    assert out["view"]["kind"] == "money"
    s, _ = cafe.turn(s, {"number": var["change"] + 100})   # 오답
    assert s["helpCount"] == 0
    s, _ = cafe.turn(s, {"number": var["change"]})          # 정답
    assert s["helpCount"] == 1


def test_remix_keeps_one_order_for_sum_and_change_views(st):
    stage = cafe.stage_by_id("remix")
    var = stage["variants"][0]
    order = next(o for o in var["orders"].values() if len(o["user_picks"]) == 3 and not o["over_budget"])
    st["stageId"] = "remix"
    st["variantByStage"]["remix"] = 0
    st["picked"] = {"user_picks": order["user_picks"], "order_items": order["items"],
                    "order_key": "+".join(order["user_picks"]),
                    "_sum": order["total"], "_change": order["change"]}
    vals = cafe._vals(st, stage)
    receipt = cafe._view({"view": {"kind": "receipt"}}, vals)
    money = cafe._view({"view": {"kind": "money"}}, vals)
    assert receipt["items"] == money["items"] == order["items"]
    assert receipt["total"] == money["total"] == order["total"]
    assert vals["change"] == order["change"]


# ───────────────────────── 안전망

def test_profanity_is_deflected_without_scolding(st):
    s, _ = enter(st, "line")
    s, out = cafe.turn(s, {"text": "시발"})
    assert s["safetyCount"] == 1
    assert s["phase"] == "beat", "과제 화면을 유지해야 한다"
    assert out["view"] is not None
    assert any(e["event"] == "safety" for e in s["log"])


def test_three_strikes_soft_ends_the_session(st):
    s, _ = enter(st, "line")
    for _ in range(3):
        s, out = cafe.turn(s, {"text": "병신"})
    assert s["safetyCount"] == 3
    assert s["phase"] == "done"
    assert {"type": "soft_end"} in out["effects"]


def test_safety_records_raw_input_for_teacher(st):
    s, _ = enter(st, "line")
    s, _ = cafe.turn(s, {"text": "지랄하네"})
    entry = next(e for e in s["log"] if e["event"] == "safety")
    assert entry["raw"] == "지랄하네", "교사 화면이 원문 그대로를 보여줘야 한다"


def test_button_input_skips_safety_check(st):
    """버튼·숫자패드는 검사 대상이 아니다 (오탐으로 학습을 끊지 않는다)."""
    s, _ = enter(st, "line")
    s, _ = cafe.turn(s, {"choice": "왼쪽 줄", "viaTap": True, "text": "왼쪽 줄"})
    assert s["safetyCount"] == 0


# ───────────────────────── 말풍선 분리

def test_long_utterance_is_split_into_bubbles():
    long = "나 오늘 카페에 처음 와봤어 그래서 조금 무서워. 근데 너랑 같이 오니까 하나도 안 무섭다 정말 고마워."
    bubbles = cafe._bubbles(long)
    assert bubbles and len(bubbles) > 1
    assert all(len(b) <= cafe.BUBBLE_LIMIT + 10 for b in bubbles)


def test_short_utterance_is_not_split():
    assert cafe._bubbles("줄이 두 개네. 어디 서지?") is None


def test_bubble_split_counts_the_joining_space():
    """평가에서 잡힌 경계 버그: 30자+20자를 이어 붙이면 공백까지 51자인데,
    공백을 세지 않으면 딱 50자로 계산돼 한계를 넘은 말풍선이 안 쪼개졌다."""
    t = "아 진짜네, 3이 5보다 작으니까 오른쪽이 더 짧구나! 알려줘서 고마워, 오른쪽 줄에 서자!"
    assert len(t) > cafe.BUBBLE_LIMIT
    bubbles = cafe._bubbles(t)
    assert bubbles and len(bubbles) == 2
    assert all(len(b) <= cafe.BUBBLE_LIMIT for b in bubbles)


def test_persona_forbids_inventing_a_form_of_address(st):
    """모르미는 아이의 나이·성별을 모른다 — 누나/형 같은 호칭을 지어내면 안 된다.
    (평가에서 한 세션 안에 '누나'와 '형'이 뒤바뀐 사례가 나왔다.)"""
    assert "호칭을 지어내지 마라" in cafe.PERSONA
    for w in ("누나", "언니", "오빠"):
        assert w in cafe.PERSONA, f"금지 호칭 '{w}' 가 페르소나 규칙에 명시돼야 한다"


# ───────────────────────── 리믹스

def test_remix_chains_all_four_stages(st):
    remix = cafe.stage_by_id("remix")
    assert remix["requires"] == "change"
    ids = [b["id"] for b in remix["beats"]]
    assert any(i.startswith("line_") for i in ids)
    assert any(i.startswith("count_") for i in ids)
    assert any(i.startswith("pay_") for i in ids)
    assert any(i.startswith("change_") for i in ids)


# ───────────────────────── 누적 기록·업적

def test_achievements_accumulate_across_sessions(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    ach = [{"id": "help10", "need": 10, "label": "10번"}]

    s1 = {"id": "a", "learnerId": "kid", "helpCount": 6, "cleared": ["line"],
          "unlocked": ["line", "count"], "startedAt": 0, "log": [], "safetyCount": 0}
    r1 = store.finish_session("kid", s1, ach)
    assert r1["helpTotal"] == 6 and r1["newAchievements"] == []

    s2 = {"id": "b", "learnerId": "kid", "helpCount": 5, "cleared": ["count"],
          "unlocked": ["line", "count", "pay"], "startedAt": 0, "log": [], "safetyCount": 0}
    r2 = store.finish_session("kid", s2, ach)
    assert r2["helpTotal"] == 11, "세션이 끝나도 누적된다"
    assert [a["id"] for a in r2["newAchievements"]] == ["help10"]
    assert sorted(store.load("kid")["cleared"]) == ["count", "line"]


def test_same_session_saved_twice_does_not_double_count(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    s = {"id": "x", "learnerId": "kid", "helpCount": 4, "cleared": [],
         "unlocked": [], "startedAt": 0, "log": [], "safetyCount": 0}
    store.finish_session("kid", s, [])
    s["helpCount"] = 7                      # 같은 세션에서 3번 더 도와줌
    r = store.finish_session("kid", s, [])
    assert r["helpTotal"] == 7, "차분만 더해야 한다 (4 + 3)"


def test_teacher_report_flags_where_the_child_got_stuck(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", tmp_path)
    s = {"id": "y", "learnerId": "kid", "helpCount": 1, "cleared": [], "unlocked": [],
         "startedAt": 0, "safetyCount": 0,
         "log": [{"stage": "line", "event": "wrong", "raw": "몰라요"},
                 {"stage": "line", "event": "ladder", "rung": 1},
                 {"stage": "line", "event": "passed_without_answer", "attempts": 3},
                 {"stage": "count", "event": "correct", "attempts": 1},
                 {"stage": "count", "event": "stage_clear"}]}
    store.finish_session("kid", s, [])
    rep = store.teacher_report("kid")
    assert rep["stageStats"]["line"]["level"] == "보충 필요"
    assert rep["stageStats"]["count"]["level"] == "완료"
    assert rep["sessions"][0]["log"][0]["raw"] == "몰라요", "원문 보존"


def test_korean_number_words_are_accepted(st):
    """'세 명'처럼 한글 수사로 답한 아이를 오답 처리하면 안 된다 (판정은 관대하게)."""
    s, _ = enter(st, "line")
    var = v("line")
    ko = {1:"한", 2:"두", 3:"세", 4:"네", 5:"다섯"}
    s, _ = cafe.turn(s, {"text": f'왼쪽에 {ko[var["left"]]}명 오른쪽에 {ko[var["right"]]}명이써'})
    assert s["helpCount"] == 1, "한글 수사를 못 읽어 정답이 오답이 됐다"


def test_number_parser_does_not_misread_ordinary_words():
    """'네가', '세워' 같은 말을 숫자로 오독하면 엉뚱한 판정이 난다."""
    assert cafe._nums("네가 세워둔 거 맞지") == []
    assert cafe._nums("두 개랑 세 명") == [2, 3]
    assert cafe._nums("8000원") == [8000]
    assert cafe._nums("1,500원") == [1500]


def test_stage2_does_not_name_a_drink_that_stage3_contradicts():
    """스테이지2가 특정 음료를 못박으면 스테이지3의 선택과 어긋난다 (변형이 서로 독립적이라서).
    고르는 행위는 스테이지3이 맡는다."""
    pick_beat = next(b for b in cafe.stage_by_id("count")["beats"] if b["id"] == "pick")
    blob = json.dumps(pick_beat, ensure_ascii=False)
    assert "mormi_pick_name" not in blob
    for var in cafe.stage_by_id("count")["variants"]:
        assert "mormi_pick" not in var


# ───────────────────────── 이미지 에셋

def test_every_content_icon_has_an_asset_file():
    """콘텐츠가 참조하는 아이콘에 실제 파일이 없으면 글자 폴백으로 조용히 떨어진다."""
    from pathlib import Path
    assets = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "assets"
    icons = set()

    def walk(o):
        if isinstance(o, dict):
            if isinstance(o.get("icon"), str):
                icons.add(o["icon"])
            for x in o.values():
                walk(x)
        elif isinstance(o, list):
            for x in o:
                walk(x)

    walk(cafe.content())
    missing = [i for i in sorted(icons) if not (assets / f"{i}.png").exists()]
    assert not missing, f"에셋 없음: {missing} (python scripts/gen_assets.py 로 생성)"


def test_frontend_uses_absolute_asset_paths():
    """페이지 주소가 /cafe (뒤 슬래시 없음)라 상대경로는 /assets/... 로 풀려 404 가 난다.
    폴백이 있어 화면은 멀쩡해 보이므로 테스트로 잡아야 한다."""
    from pathlib import Path
    html = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "index.html").read_text(encoding="utf-8")
    assert 'src="/cafe/assets/' in html
    assert 'src="assets/' not in html, "상대경로 에셋 참조 — /cafe 에서 404 난다"


def test_assets_stay_small_enough_for_mobile():
    """생성 원본은 장당 1.5MB다. 줄이지 않으면 20장에 31MB — 모바일 첫 로딩이 무거워진다."""
    from pathlib import Path
    assets = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "assets"
    pngs = list(assets.glob("*.png"))
    if not pngs:
        return
    total = sum(p.stat().st_size for p in pngs)
    biggest = max(pngs, key=lambda p: p.stat().st_size)
    assert total < 8 * 1024 * 1024, f"에셋 총 {total // 1024 // 1024}MB — gen_assets.py --optimize-only 실행"
    assert biggest.stat().st_size < 700 * 1024, f"{biggest.name} 이 너무 크다"


# ───────────────────────── 반복해도 지루하지 않게

def test_each_stage_has_enough_variants():
    """반복 학습이 전제인 앱이다. 변형이 적으면 몇 번 만에 같은 문제가 다시 나온다."""
    need = {"line": 15, "count": 15, "pay": 12, "change": 10, "remix": 8}
    for stage in cafe.stages():
        n = len(stage["variants"])
        assert n >= need[stage["id"]], f"{stage['id']}: 변형 {n}개 (최소 {need[stage['id']]}개)"


def test_no_two_variants_show_the_same_screen():
    """변형이 많아도 화면이 똑같으면 다양성이 아니다."""
    def screen_key(sid, v):
        if sid == "line":
            return (v["left"], v["right"])
        if sid == "count":
            return (v["kind"], v["a"], v["b"], v["label_a"], v["label_b"])
        if sid == "pay":
            return (v["mormi_pick"], tuple(sorted(i["id"] for i in v["board"])))
        if sid == "change":
            return tuple(i["id"] for i in v["order_items"])
        return (v["left"], v["right"], v["a"], v["b"], v["mormi_pick"])

    for stage in cafe.stages():
        keys = [screen_key(stage["id"], v) for v in stage["variants"]]
        assert len(set(keys)) == len(keys), f"{stage['id']}: 화면이 겹치는 변형이 있다"


def test_answers_are_spread_out():
    """답이 늘 같은 수면 아이가 문제를 푸는 게 아니라 답을 외운다."""
    answers = {
        "count": {v["total"] for v in cafe.stage_by_id("count")["variants"]},
        "change": {v["change"] for v in cafe.stage_by_id("change")["variants"]},
    }
    assert len(answers["count"]) >= 7, f"메뉴 세기 답이 {len(answers['count'])}가지뿐"
    assert len(answers["change"]) >= 8, f"거스름돈 답이 {len(answers['change'])}가지뿐"


def test_frontend_actually_uses_the_generated_scene_art():
    """배경 3장을 만들어 놓고 프론트에 안 붙여서 '카페처럼 안 보인다'는 지적을 받았다.
    생성한 에셋이 실제로 화면에 쓰이는지 확인한다."""
    from pathlib import Path
    html = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "index.html").read_text(encoding="utf-8")
    scenes = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "cafe-scenes.js").read_text(encoding="utf-8")
    for asset in ("bg-menu-wall", "bg-order-counter", "bg-checkout-close", "bill-10000"):
        assert asset in scenes, f"{asset} 에셋이 통합 카페 장면 어디에도 안 쓰인다"
    for asset in ("mormi-excited", "mormi-puzzled", "mormi-aha"):
        assert asset in html, f"{asset} 에셋이 화면 어디에도 안 쓰인다"
    queue_js = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "queue-scene.js").read_text(encoding="utf-8")
    assert "bg-queue" in queue_js, "줄 서기 전용 통합 카페 배경이 쓰이지 않는다"


def test_frontend_has_the_onboarding_flow():
    """이름 입력 → 테마 고르기 → 스테이지 맵 순서."""
    from pathlib import Path
    html = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "index.html").read_text(encoding="utf-8")
    for probe in ("scrName", "scrTheme", "scrPlay", "map-hero", "/cafe/themes"):
        assert probe in html, f"온보딩 요소 누락: {probe}"


def test_child_name_reaches_the_speaker(st, monkeypatch):
    """이름을 알면 모르미가 이름으로 부를 수 있어야 한다 (성별 짐작 호칭 대신)."""
    s = cafe.new_state("t", "재용")
    assert s["childName"] == "재용"
    s["_childText"] = ""
    PROMPTS.clear()
    cafe._speak(s, "인사하라.")
    assert "[아이 이름] 재용" in PROMPTS[-1]
    assert "이름이 주어지면 그 이름으로 부르고" in PROMPTS[-1]


# ───────────────────────── 줄 서기 통합 장면

def _queue_scene_source() -> str:
    from pathlib import Path
    path = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "queue-scene.js"
    assert path.exists(), "줄 서기 통합 장면 모듈 cafe/queue-scene.js 가 없다"
    return path.read_text(encoding="utf-8")


def test_queue_scene_exports_pure_layout_contract():
    """장면 좌표와 손님 선택은 DOM 밖에서도 검증 가능한 순수 함수여야 한다."""
    js = _queue_scene_source()
    for name in ("QUEUE_SLOTS", "CUSTOMERS", "hashSeed", "getQueueLayout", "renderQueueScene"):
        assert name in js, f"줄 장면 계약 누락: {name}"
    assert "window.MormiQueueScene" in js


def test_queue_scene_has_five_perspective_slots_per_side():
    """각 줄은 1~5명을 원근 좌표에 배치할 수 있어야 한다."""
    import re
    js = _queue_scene_source()
    left = re.search(r"left:\s*\[(.*?)\]\s*,\s*right:", js, re.S)
    right = re.search(r"right:\s*\[(.*?)\]\s*\}", js, re.S)
    assert left and right, "좌우 원근 좌표 배열을 찾을 수 없다"
    assert left.group(1).count("{x:") == 5
    assert right.group(1).count("{x:") == 5


def test_queue_people_are_large_and_lines_stay_visually_close():
    """손님이 직원보다 지나치게 작거나 두 줄이 화면 양끝으로 벌어지면 카페 줄처럼 안 보인다."""
    import re
    js = _queue_scene_source()
    left = re.search(r"left:\s*\[(.*?)\]\s*,\s*right:", js, re.S).group(1)
    right = re.search(r"right:\s*\[(.*?)\]\s*\}", js, re.S).group(1)
    parse = lambda block: [tuple(map(int, m)) for m in re.findall(r"\{x:(\d+),y:(\d+),width:(\d+)\}", block)]
    left_slots, right_slots = parse(left), parse(right)
    widths = [slot[2] for slot in left_slots]
    assert widths[0] >= 15, "카운터 쪽 손님이 직원에 비해 너무 작다"
    assert widths[-1] >= 30, "가까운 손님이 원근감 없이 너무 작다"
    assert all(a < b for a, b in zip(widths, widths[1:])), "앞으로 올수록 커져야 한다"
    assert right_slots[-1][0] - left_slots[-1][0] <= 44, "두 줄 간격이 너무 넓다"
    assert left_slots[0][1] >= 42, "먼 손님이 커졌을 때 카운터를 가릴 수 있다"


def test_frontend_loads_integrated_queue_scene_assets():
    """줄 장면 모듈과 스타일은 /cafe 에서 절대경로로 로드해야 한다."""
    from pathlib import Path
    html = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "index.html").read_text(encoding="utf-8")
    assert 'href="/cafe/assets/queue-scene.css"' in html
    assert 'src="/cafe/assets/queue-scene.js"' in html


def test_old_separated_queue_cards_are_removed_from_line_renderer():
    """카페 그림과 사람 카드가 분리된 기존 구조로 돌아가면 안 된다."""
    from pathlib import Path
    html = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "index.html").read_text(encoding="utf-8")
    start = html.index('if(v.kind === "lines")')
    end = html.index('else if(["tally", "menu", "receipt", "money"]', start)
    renderer = html[start:end]
    assert 'renderQueueScene' in renderer
    assert 'queue-view' in renderer
    assert 'class="floor"' not in renderer
    assert 'class="queues"' not in renderer


def test_queue_scene_contract_includes_touch_hints_and_fallbacks():
    """통합 장면은 좌우 터치, 두 힌트, 이미지 실패 대체를 모두 가져야 한다."""
    js = _queue_scene_source()
    for token in ("queue-hitbox", "data-queue", "queue-number", "hintAnimation",
                  "activeQueue", "selectedQueue", "onerror"):
        assert token in js, f"줄 장면 상태/폴백 누락: {token}"


def test_queue_assets_include_background_and_ten_customers():
    """줄 장면은 빈 카페 배경 한 장과 투명 손님 최소 10종을 사용한다."""
    from pathlib import Path
    assets = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "assets"
    expected = [assets / "bg-queue.png"] + [
        assets / "queue-customers" / f"customer-{i}.png" for i in range(1, 11)
    ]
    missing = [p.name for p in expected if not p.exists()]
    assert not missing, f"줄 장면 에셋 누락: {missing}"


def test_queue_customer_assets_are_mobile_sized_transparent_pngs():
    """손님 원본을 그대로 넣으면 모바일 로딩이 무거우며 배경 합성도 불가능하다."""
    from pathlib import Path
    from PIL import Image
    root = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "assets" / "queue-customers"
    for i in range(1, 11):
        path = root / f"customer-{i}.png"
        assert path.exists(), f"{path.name} 없음"
        with Image.open(path) as image:
            assert image.mode == "RGBA", f"{path.name}: 투명 PNG가 아니다"
            assert image.width <= 384 and image.height <= 512, f"{path.name}: 모바일용으로 줄이지 않았다"
            alpha = image.getchannel("A")
            assert alpha.getextrema()[0] == 0, f"{path.name}: 투명 영역이 없다"
        assert path.stat().st_size < 300 * 1024, f"{path.name}: 300KB 이상"


def test_queue_background_is_mobile_sized():
    """배경은 한 화면에 한 번 보이지만 1MB를 넘기지 않도록 실제 표시 폭에 맞춘다."""
    from pathlib import Path
    from PIL import Image
    path = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "assets" / "bg-queue.png"
    assert path.exists()
    with Image.open(path) as image:
        assert image.width <= 640 and image.height <= 900
    assert path.stat().st_size < 700 * 1024, "줄 배경이 모바일용으로 최적화되지 않았다"


def test_asset_generator_documents_queue_background_and_customers():
    """생성 에셋은 일회성 파일이 아니라 같은 규칙으로 다시 만들 수 있어야 한다."""
    import importlib.util
    from pathlib import Path
    path = Path(cafe.CONTENT_PATH).parent.parent / "scripts" / "gen_assets.py"
    spec = importlib.util.spec_from_file_location("mormi_gen_assets", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert "bg-queue" in module.ITEMS
    for i in range(1, 11):
        assert f"customer-{i}" in module.ITEMS
        assert "rear three-quarter" in module.ITEMS[f"customer-{i}"]
        assert "queue-customers" in str(module.destination_for(f"customer-{i}"))
        assert module.max_side_for(f"customer-{i}") == 512
    assert module.max_side_for("bg-queue") == 768


# ───────────────────────── 같은 카페, 다른 카메라 구도

def _continuous_scene_source() -> str:
    from pathlib import Path
    path = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "cafe-scenes.js"
    assert path.exists(), "스테이지 2~5 통합 장면 모듈 cafe/cafe-scenes.js 가 없다"
    return path.read_text(encoding="utf-8")


def test_continuous_cafe_scene_module_contract():
    """메뉴·주문·계산 장면은 하나의 재사용 가능한 렌더러 계약을 가져야 한다."""
    js = _continuous_scene_source()
    for name in ("renderCafeScene", "renderTallyScene", "renderMenuScene",
                 "renderReceiptScene", "renderMoneyScene", "sceneSeed"):
        assert name in js, f"통합 장면 계약 누락: {name}"
    assert "window.MormiCafeScenes" in js


def test_continuous_scene_assets_exist_and_are_mobile_sized():
    """같은 카페의 네 카메라 구도는 모바일 크기로 프로젝트에 저장되어야 한다."""
    from pathlib import Path
    from PIL import Image
    assets = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "assets"
    for name in ("bg-menu-wall.png", "bg-order-counter.png",
                 "bg-checkout-close.png", "bg-cafe-ending.png"):
        path = assets / name
        assert path.exists(), f"연속 장면 배경 누락: {name}"
        with Image.open(path) as image:
            assert image.width <= 640 and image.height <= 900
        assert path.stat().st_size < 700 * 1024, f"{name}: 모바일용으로 최적화되지 않았다"


def test_legacy_detached_cards_are_not_used_by_render_view():
    """장면과 메뉴·영수증·지폐가 다시 분리 카드로 돌아가면 안 된다."""
    from pathlib import Path
    html = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "index.html").read_text(encoding="utf-8")
    start = html.index("function renderView")
    end = html.index("function renderBubbles", start)
    renderer = html[start:end]
    assert "MormiCafeScenes.renderCafeScene" in renderer
    for legacy in ('sceneTop("bg-menu"', 'class="tally"',
                   'class="receipt"', 'class="money"'):
        assert legacy not in renderer, f"분리 카드 렌더가 남아 있다: {legacy}"


def test_asset_generator_documents_continuous_backgrounds():
    """연속 배경은 같은 스타일로 다시 생성할 수 있도록 프롬프트가 기록되어야 한다."""
    import importlib.util
    from pathlib import Path
    path = Path(cafe.CONTENT_PATH).parent.parent / "scripts" / "gen_assets.py"
    spec = importlib.util.spec_from_file_location("mormi_continuous_assets", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    for name in ("bg-menu-wall", "bg-order-counter",
                 "bg-checkout-close", "bg-cafe-ending"):
        assert name in module.ITEMS
        assert module.max_side_for(name) == 768


def test_cafe_page_loads_continuous_scene_assets():
    """FastAPI가 통합 장면 JS·CSS를 제공하고 카페 페이지가 이를 로드해야 한다."""
    from fastapi.testclient import TestClient
    from mormi_engine.api import app
    client = TestClient(app)
    html = client.get("/cafe").text
    assert 'href="/cafe/assets/cafe-scenes.css"' in html
    assert 'src="/cafe/assets/cafe-scenes.js"' in html
    assert client.get("/cafe/assets/cafe-scenes.js").status_code == 200
    assert client.get("/cafe/assets/cafe-scenes.css").status_code == 200


def test_change_view_includes_the_ordered_item():
    """계산대 장면에는 가격뿐 아니라 실제 주문한 메뉴도 보여야 한다."""
    items = [{"name": "딸기 스무디", "icon": "smoothie", "price": 3200}]
    view = cafe._view({"view": {"kind": "money"}}, {
        "allowance": 10000, "total": 3200, "order_items": items,
    })
    assert view["items"] == items


def test_menu_scene_only_allows_taps_during_pick_input():
    """메뉴 세기 마무리 화면에서는 상품이 선택 버튼처럼 동작하면 안 된다."""
    js = _continuous_scene_source()
    assert 'uiState.input === "menu_multi"' in js
    assert '(canPick && !mormiSelected) ? "" : "disabled"' in js


def test_receipt_view_preserves_the_user_item_icon():
    """사용자가 고른 메뉴 그림은 선택 화면에서 영수증까지 유지되어야 한다."""
    items = [{"name": "라떼", "price": 3500, "icon": "latte"},
             {"name": "쿠키", "price": 2000, "icon": "cookie"}]
    view = cafe._view({"view": {"kind": "receipt"}}, {
        "order_items": items, "_sum": 5500, "allowance": 10000,
    })
    assert view["items"][1]["icon"] == "cookie"


def test_stage_finish_returns_the_wide_cafe_completion_scene():
    """완료 보상은 맵으로 즉시 끊기기 전에 같은 카페의 넓은 구도를 포함해야 한다."""
    source = _continuous_scene_source()
    assert "renderCompletionScene" in source
    assert '"bg-cafe-ending"' in source
    from pathlib import Path
    engine = (Path(cafe.CONTENT_PATH).parent.parent / "mormi_engine" / "cafe.py").read_text(encoding="utf-8")
    assert 'view={"kind": "completion"}' in engine


def test_scene_seed_actually_changes_item_order():
    """seed는 반환만 하지 않고 상품 배치 순서를 결정하는 데 사용되어야 한다."""
    source = _continuous_scene_source()
    assert "deterministicOrder" in source
    assert "sceneSeed(uiState.seed" in source


# ───────────────────────── 큰 고정 메뉴판·실제 결제 구도

def test_menu_scene_uses_a_fixed_large_board_layout():
    """메뉴 카드는 작은 배경 칸 위에 떠 있지 않고 큰 고정 메뉴판 안에 있어야 한다."""
    from pathlib import Path
    root = Path(cafe.CONTENT_PATH).parent.parent / "cafe"
    js = (root / "cafe-scenes.js").read_text(encoding="utf-8")
    css = (root / "cafe-scenes.css").read_text(encoding="utf-8")
    assert '"bg-menu-board-close"' in js
    assert "grid-template-columns:repeat(2,minmax(0,1fr))" in css
    assert "min-height:56px" in css
    assert "font-size:14px" in css
    assert "aria-pressed" in js
    assert "left:12%;right:10%" in css


def test_checkout_uses_a_hand_holding_the_bill_without_floating_copy():
    """지폐는 공중 스티커가 아니라 아래에서 내미는 손 소품이어야 한다."""
    source = _continuous_scene_source()
    assert 'ASSET("hand-bill-10000")' in source
    assert "cafe-payment-hand" in source
    money_start = source.index("function renderMoneyScene")
    money_end = source.index("function renderCompletionScene", money_start)
    money = source[money_start:money_end]
    assert "10,000원 내기" not in money
    assert "cafe-paying-hand" not in money
    from pathlib import Path
    css = (Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "cafe-scenes.css").read_text(encoding="utf-8")
    assert "right:22%" in css


def test_redesigned_menu_and_hand_assets_are_mobile_ready():
    from pathlib import Path
    from PIL import Image
    assets = Path(cafe.CONTENT_PATH).parent.parent / "cafe" / "assets"
    for name in ("bg-order-counter-v2.png", "hand-bill-10000.png"):
        path = assets / name
        assert path.exists(), f"재설계 에셋 누락: {name}"
        with Image.open(path) as image:
            assert image.width <= 768 and image.height <= 1024
            if name.startswith("hand-"):
                assert image.mode == "RGBA"
                assert image.getchannel("A").getextrema()[0] == 0
        assert path.stat().st_size < 700 * 1024

# -*- coding: utf-8 -*-
"""content/cafe.json 생성기 — 카페 스토리라인의 단일 진실 공급원.

왜 생성기인가:
  변형(variants)의 파생값(합계·거스름돈·짧은 줄·예산 초과 여부)을 전부 사전 계산해
  넣어야 한다 (런타임 계산·LLM 계산 금지). 손으로 쓰면 산수가 어긋나기 쉬우므로
  여기서 계산해 굽고, tests/test_cafe_content.py 가 다시 검산한다.

발화 원칙 (CAFE_TODO 0절):
  이 파일에는 **모르미가 그대로 읽을 완성 문장을 넣지 않는다.** 비트마다 담는 것은
  발화 지시문의 '재료'뿐이다:
    situation — 지금 무슨 상황인지 (모르미가 아는 사실)
    goal      — 이번 턴에 모르미가 해야 할 일
    forbid    — 절대 말하면 안 되는 것 (거의 항상 '정답을 먼저 말하지 마라')
  화면 안내문(narration)만 고정 문구를 허용한다 — 이건 모르미가 아니라 시스템의 말이다.

실행: python scripts/build_cafe_content.py
"""
import json
import itertools
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "content" / "cafe.json"

ALLOWANCE = 10000  # 엄마한테 받은 용돈 (고정)

# ───────────────────────── 메뉴 마스터 (가격은 전부 100원 단위)

DRINKS = {
    "americano": {"name": "아메리카노", "price": 2500, "icon": "americano"},
    "lemonade":  {"name": "레몬에이드", "price": 2600, "icon": "lemonade"},
    "latte":     {"name": "카페라떼",   "price": 3500, "icon": "latte"},
    "cocoa":     {"name": "코코아",     "price": 3800, "icon": "cocoa"},
    "juice":     {"name": "오렌지주스", "price": 4200, "icon": "juice"},
    "milktea":   {"name": "밀크티",     "price": 4500, "icon": "milktea"},
    "smoothie":  {"name": "딸기스무디", "price": 5500, "icon": "smoothie"},
}
DESSERTS = {
    "cookie":  {"name": "쿠키",       "price": 2000, "icon": "cookie"},
    "donut":   {"name": "도넛",       "price": 2400, "icon": "donut"},
    "macaron": {"name": "마카롱",     "price": 2800, "icon": "macaron"},
    "bread":   {"name": "소금빵",     "price": 3300, "icon": "bread"},
    # 케이크는 '예산 초과' 역할을 맡는다 — 어떤 음료와 짝지어도 용돈 10000원을 넘도록
    # 6800원으로 둔다 (가장 싼 음료 아메리카노 2500원과만 함께 살 수 있다).
    "cake":    {"name": "조각케이크", "price": 6800, "icon": "cake"},
}
ALL_ITEMS = {**DRINKS, **DESSERTS}


def menu(ids: list[str]) -> list[dict]:
    """메뉴판에 깔릴 항목 — 화면 렌더용 (그림·이름·가격)."""
    return [{"id": i, "category": "drink" if i in DRINKS else "dessert", **ALL_ITEMS[i]} for i in ids]


def order_key(ids: list[str]) -> str:
    """선택 순서와 무관한 주문 조회 키."""
    return "+".join(sorted(ids))


def build_orders(board_ids: list[str], mormi_pick: str) -> dict[str, dict]:
    """아이의 1~3개 선택에 대한 합계·거스름돈을 콘텐츠 생성 시점에 계산한다."""
    selectable = [item_id for item_id in board_ids if item_id != mormi_pick]
    orders = {}
    for count in range(1, 4):
        for combo in itertools.combinations(selectable, count):
            user_picks = sorted(combo)
            items = menu([mormi_pick, *user_picks])
            total = sum(item["price"] for item in items)
            orders[order_key(user_picks)] = {
                "user_picks": user_picks,
                "items": items,
                "total": total,
                "change": ALLOWANCE - total,
                "over_budget": total > ALLOWANCE,
            }
    return orders


# ───────────────────────── 스테이지 1 — 줄 고르기 (수 세기 · 크기 비교)

def stage1_variants() -> list[dict]:
    # 1~5 에서 서로 다른 두 수의 모든 조합(20가지). 같은 흐름이라도 매번 다른 문제가 되도록
    # 변형을 최대로 깔아 둔다 — 반복이 지루해지는 걸 막는 가장 값싼 방법이다.
    out = []
    for left, right in [(a, b) for a in range(1, 6) for b in range(1, 6) if a != b]:
        shorter = "left" if left < right else "right"
        out.append({
            "left": left, "right": right,
            "shorter": shorter,                                   # 사전 계산: 짧은 줄
            "shorter_ko": "왼쪽" if shorter == "left" else "오른쪽",
            "longer_ko": "오른쪽" if shorter == "left" else "왼쪽",
            "fewer": min(left, right), "more": max(left, right),
        })
    return out


STAGE1 = {
    "id": "line",
    "no": 1,
    "title": "줄 서기",
    "concept": "수 세기 · 수 크기 비교",
    "requires": None,
    "scene": "counter",
    "intro": {
        "situation": "너는 오늘 용돈을 받아서 아이와 함께 카페에 처음 왔다. 혼자 온 적이 없어서 조금 무섭다.",
        "goal": "카페에 와서 설렘 반 걱정 반인 마음을 짧게 말하고, 같이 있어줘서 든든하다고 하라.",
        "forbid": "줄이나 사람 수 이야기는 아직 꺼내지 마라.",
    },
    "beats": [
        {
            "id": "count",
            "view": {"kind": "lines", "badges": 0},
            "narration": "왼쪽 줄에는 몇 명이 있고, 오른쪽 줄에는 몇 명이 있는지 모르미에게 알려주자!",
            "ask": {
                "situation": "주문하는 곳 앞에 줄이 두 개 있다. 너는 각 줄에 몇 명이 서 있는지 세지 못한다.",
                "goal": "줄이 두 개라 어디에 서야 할지 모르겠다고 말하고, 각 줄에 몇 명이 있는지 세어 달라고 부탁하라.",
                "forbid": "사람 수를 네가 세거나 숫자를 말하지 마라. 어느 줄이 짧은지도 말하지 마라.",
            },
            "teach": "숫자 세기",
            "input": {"mode": "numpad2", "labels": ["왼쪽 줄", "오른쪽 줄"]},
            "expect": {"type": "pair", "keys": ["left", "right"]},
            "ladder": [
                {
                    "view": {"kind": "lines", "badges": 0},
                    "goal": "숫자가 잘 안 맞은 것 같다. 아이를 탓하지 말고, 손가락으로 사람을 하나씩 짚으면서 왼쪽부터 같이 세어 보자고 제안하라.",
                    "forbid": "정답 숫자를 말하지 마라.",
                },
                {
                    "view": {"kind": "lines", "badges": "all"},
                    "goal": "화면에서 사람마다 번호가 하나씩 켜진다. 번호를 같이 따라 읽어 보자고 하라.",
                    "forbid": "정답 숫자를 네 입으로 먼저 말하지 마라. 번호는 화면이 보여준다.",
                },
            ],
            "aha": {
                "goal": "아이가 세어 준 왼쪽 {left}명, 오른쪽 {right}명을 그대로 되뇌며 이제 알겠다고 하라. 아이 덕분에 알게 됐다고 짧게 고마움을 표현하라.",
                "forbid": "어느 줄이 짧은지는 아직 말하지 마라 — 그건 다음에 배운다.",
            },
        },
        {
            "id": "choose",
            "view": {"kind": "lines", "badges": "all"},
            "narration": "모르미가 어느 줄에 서야 할까? 짧은 줄을 골라주자!",
            "ask": {
                "situation": "아이가 왼쪽 {left}명, 오른쪽 {right}명이라고 알려줬다. 너는 아직 어느 쪽이 더 짧은 줄인지 모른다.",
                "goal": "사람이 더 많은 {longer_ko} 줄이 왠지 더 빨리 줄어들 것 같다고 착각해서, {longer_ko} 줄에 서면 되겠냐고 아이에게 물어라. 확신에 찬 말투로.",
                "forbid": "짧은 줄이 어느 쪽인지 알고 있는 티를 내지 마라. 네 생각이 틀렸다는 것도 아직 모른다.",
            },
            "teach": "어떤 수가 더 큰지, 숫자 비교",
            "input": {"mode": "choices", "choices": ["왼쪽 줄", "오른쪽 줄"]},
            "expect": {"type": "choice", "key": "shorter", "map": {"왼쪽 줄": "left", "오른쪽 줄": "right"}},
            "ladder": [
                {
                    "view": {"kind": "lines", "badges": "all"},
                    "goal": "아이가 네 착각에 동의했거나 긴 줄을 골랐다. 혼내지 말고, 자신이 없어졌다는 듯이 두 줄을 다시 같이 보자고 하라. {fewer}명과 {more}명 중 어느 쪽이 더 적은지 물어라.",
                    "forbid": "답을 말하지 마라. '틀렸어'라고 하지 마라.",
                },
                {
                    "view": {"kind": "lines", "badges": "all", "compare": True},
                    "goal": "화면에서 두 줄의 길이를 나란히 견줘 보여준다. 짧은 줄이 어느 쪽인지 손가락으로 짚어 달라고 하라.",
                    "forbid": "정답을 네 입으로 말하지 마라.",
                },
            ],
            "aha": {
                "goal": "아이가 {shorter_ko} 줄이 짧다고 고쳐줬다. {fewer}가 {more}보다 작아서 {shorter_ko} 줄이 더 짧다는 걸 이제 깨달았다고 하라. 아이의 말을 인용해 고맙다고 하고, {shorter_ko} 줄에 서자고 말하라.",
                "forbid": "설명을 길게 늘어놓지 마라.",
            },
        },
    ],
    "outro": {
        "goal": "줄을 서서 기다리는 중이다. 혼자였으면 어느 줄에 설지 몰라 한참 서 있었을 거라고 말하고, 같이 봐줘서 고맙다고 확실하게 마무리하라.",
        "forbid": "다음 스테이지 이야기를 꺼내지 마라.",
    },
    "variants": stage1_variants(),
}


# ───────────────────────── 스테이지 2 — 메뉴 세기 (한 자리 수 더하기)
# 팀 확정 결과: 1안(메뉴 종류 수)과 2안(간식 개수)을 둘 다 넣고 변형으로 섞는다.

def _snack_variant(ia: str, a: int, ib: str, b: int) -> dict:
    na, nb = ALL_ITEMS[ia]["name"], ALL_ITEMS[ib]["name"]
    return {
        "kind": "snack",
        "a": a, "b": b, "total": a + b,              # 사전 계산: 합계
        "label_a": na, "label_b": nb, "unit": "개",
        "items_a": [{"id": ia, "name": na, "icon": ALL_ITEMS[ia]["icon"]}] * a,
        "items_b": [{"id": ib, "name": nb, "icon": ALL_ITEMS[ib]["icon"]}] * b,
    }


def _menu_variant(a_ids: list[str], b_ids: list[str]) -> dict:
    return {
        "kind": "menu",
        "a": len(a_ids), "b": len(b_ids), "total": len(a_ids) + len(b_ids),
        "label_a": "음료", "label_b": "디저트", "unit": "가지",
        "items_a": menu(a_ids), "items_b": menu(b_ids),
    }


def stage2_variants() -> list[dict]:
    """메뉴 종류 세기(1안)와 간식 개수 세기(2안)를 섞는다 — 팀 확정 결과.
    같은 '한 자리 수 더하기'라도 세는 대상과 개수가 매번 달라지게 조합으로 깐다."""
    drinks = ["americano", "latte", "cocoa", "juice", "milktea"]
    sweets = ["cookie", "donut", "macaron", "bread", "cake"]
    out = []
    # 1안: 음료 a종 + 디저트 b종 (a+b ≤ 9 로 한 자리 수 덧셈 유지)
    for a, b in [(3, 2), (2, 4), (5, 1), (1, 3), (4, 3), (2, 2), (3, 4), (4, 1), (5, 4), (1, 1)]:
        out.append(_menu_variant(drinks[:a], sweets[:b]))
    # 2안: 간식 두 종류의 개수 합치기 — 종류 짝도 개수도 돌려 쓴다.
    # 합이 2~9 에 고르게 퍼지도록 개수를 고른다 (답이 늘 같은 수면 금방 외워버린다).
    snack_pairs = [("cookie", "macaron"), ("donut", "cookie"), ("macaron", "bread"),
                   ("bread", "donut"), ("cookie", "bread"), ("donut", "macaron"),
                   ("macaron", "cookie"), ("bread", "macaron")]
    counts = [(4, 3), (2, 5), (3, 3), (5, 2), (1, 4), (3, 5), (2, 1), (4, 5)]
    for (ia, ib), (a, b) in zip(snack_pairs, counts):
        out.append(_snack_variant(ia, a, ib, b))
    return out


STAGE2 = {
    "id": "count",
    "no": 2,
    "title": "메뉴 세기",
    "concept": "한 자리 수 더하기",
    "requires": "line",
    "scene": "menu",
    "intro": {
        "situation": "드디어 주문하는 곳 앞이다. 눈앞에 {label_a}랑 {label_b}가 보인다.",
        "goal": "메뉴를 보고 신이 났다고 짧게 말하라.",
        "forbid": "개수를 세거나 숫자를 말하지 마라.",
    },
    "beats": [
        {
            "id": "sum",
            "view": {"kind": "tally"},
            "narration": "{label_a}랑 {label_b}를 합치면 모두 몇 {unit}인지 모르미에게 알려주자!",
            "ask": {
                "situation": "화면에 {label_a} {a}{unit}와 {label_b} {b}{unit}가 보인다. 너는 둘을 합치면 몇 {unit}인지 셀 줄 모른다.",
                "goal": "{label_a}랑 {label_b}를 합치면 모두 몇 {unit}인지 궁금하다고 말하고, 세어 달라고 부탁하라.",
                "forbid": "합계를 네가 말하지 마라. {a}나 {b} 같은 숫자도 먼저 말하지 마라.",
            },
            "teach": "한 자리 수 더하기",
            "input": {"mode": "numpad", "label": "모두 몇 {unit}?"},
            "expect": {"type": "number", "key": "total"},
            "ladder": [
                {
                    "view": {"kind": "tally"},
                    "goal": "숫자가 잘 안 맞은 것 같다. {label_a}부터 하나씩 세고, 이어서 {label_b}를 세어 보자고 제안하라.",
                    "forbid": "합계를 말하지 마라.",
                },
                {
                    "view": {"kind": "tally", "badges": "all"},
                    "goal": "화면에서 하나씩 번호가 켜진다. 처음부터 끝까지 번호를 같이 세어 보자고 하라.",
                    "forbid": "합계를 네 입으로 먼저 말하지 마라.",
                },
            ],
            "aha": {
                # {a}·{b}는 화면 어디에도 적혀 있지 않고 '세어야만' 알 수 있는 값이다.
                # 모르미가 이걸 되뇌면 스스로 셀 줄 아는 셈이 되어 배우는 역할과 어긋난다
                # (평가에서 실제로 지적됨). 아이가 알려준 합계만 말한다.
                "goal": "{label_a}랑 {label_b}를 합치면 모두 {total}{unit}라는 걸 아이 덕분에 알게 됐다고 하라. 아이의 말을 인용해 고맙다고 하라.",
                "forbid": "덧셈 규칙을 설명하지 마라. {label_a}와 {label_b}가 각각 몇 개인지는 네가 세지 못했으니 말하지 마라.",
            },
        },
        {
            "id": "pick",
            "view": {"kind": "menu"},
            "narration": "이제 주문할 준비가 됐어!",
            "ask": {
                "situation": "메뉴가 모두 {total}{unit}라는 걸 알았다. 이제 무엇을 먹을지 정하면 된다.",
                "goal": "메뉴가 몇 가지인지 알았으니 이제 뭘 먹을지 고르면 되겠다고 신나게 말하라.",
                # 여기서 특정 메뉴를 고르면 스테이지3의 선택과 어긋난다 — 고르는 건 다음 스테이지 몫.
                "forbid": "특정 메뉴 이름을 대거나 무엇을 고르겠다고 말하지 마라. 가격 이야기도 꺼내지 마라.",
            },
            "input": {"mode": "continue"},
            "expect": {"type": "none"},
            "ladder": [],
            "aha": None,
        },
    ],
    "outro": {
        "goal": "주문할 것도 정했다. 혼자였으면 메뉴 앞에서 한참 헤맸을 거라고 말하고, 같이 봐줘서 고맙다고 확실하게 마무리하라.",
        "forbid": "다음 스테이지 이야기를 꺼내지 마라.",
    },
    "variants": [],  # 아래에서 mormi_pick 을 붙여 완성
}


def finish_stage2(variants: list[dict]) -> list[dict]:
    picks = ["latte", "cookie", "juice", "donut", "americano"]
    for v, p in zip(variants, picks):
        v["mormi_pick"] = p
        v["mormi_pick_name"] = ALL_ITEMS[p]["name"]
        v["mormi_pick_icon"] = ALL_ITEMS[p]["icon"]
    return variants


# ───────────────────────── 스테이지 3 — 음료 계산하기 (3~4자리 더하기)

def stage3_variants() -> list[dict]:
    # 모르미 메뉴를 포함한 6개 메뉴. 모든 판은 음료 3개 이상·디저트 2개 이상이며,
    # 저렴한 세 항목 조합과 예산을 넘는 조합이 함께 존재한다.
    specs = [
        ("americano", ["americano", "lemonade", "latte", "cookie", "donut", "cake"]),
        ("lemonade", ["lemonade", "americano", "milktea", "cookie", "macaron", "cake"]),
        ("americano", ["americano", "lemonade", "juice", "cookie", "donut", "cake"]),
        ("lemonade", ["lemonade", "americano", "milktea", "cookie", "donut", "cake"]),
        ("americano", ["americano", "lemonade", "smoothie", "cookie", "donut", "cake"]),
        ("lemonade", ["lemonade", "americano", "latte", "cookie", "macaron", "cake"]),
        ("americano", ["americano", "lemonade", "cocoa", "cookie", "macaron", "cake"]),
        ("lemonade", ["lemonade", "americano", "juice", "cookie", "donut", "cake"]),
        ("americano", ["americano", "lemonade", "milktea", "cookie", "donut", "cake"]),
        ("lemonade", ["lemonade", "americano", "smoothie", "cookie", "donut", "cake"]),
        ("americano", ["americano", "lemonade", "latte", "cookie", "macaron", "cake"]),
        ("lemonade", ["lemonade", "americano", "cocoa", "cookie", "donut", "cake"]),
    ]
    out = []
    for pick, board_ids in specs:
        orders = build_orders(board_ids, pick)
        out.append({
            "mormi_pick": pick,
            "mormi_pick_name": ALL_ITEMS[pick]["name"],
            "mormi_pick_icon": ALL_ITEMS[pick]["icon"],
            "mormi_price": ALL_ITEMS[pick]["price"],
            "allowance": ALLOWANCE,
            "board": menu(board_ids),
            "orders": orders,
        })
    return out


STAGE3 = {
    "id": "pay",
    "no": 3,
    "title": "음료 계산하기",
    "concept": "3~4자리 수 더하기",
    "requires": "count",
    "scene": "menu",
    "intro": {
        "situation": "엄마한테 용돈 {allowance}원을 받아서 왔다. 너는 {mormi_pick_name}을(를) 고르기로 했다.",
        # 이 시점엔 메뉴판이 아직 화면에 없다. 여기서 고르라고 하면 아이는 뭘 보고 골라야 할지 모른다
        # (평가에서 'answerable' 로 지적됨). 고르라는 말은 메뉴판이 뜨는 다음 비트에서 한다.
        "goal": "엄마한테 용돈을 받아 왔다고 자랑스럽게 말하라.",
        "forbid": "가격을 더하거나 합계를 말하지 마라. 아직 메뉴판이 안 보이니 무엇을 고르라고 하지 마라.",
    },
    "beats": [
        {
            "id": "choose_item",
            "view": {"kind": "menu", "selectable": True},
            "narration": "먹고 싶은 메뉴를 한 개부터 세 개까지 골라보자!",
            "ask": {
                "situation": "메뉴판이 펼쳐져 있고, 너는 {mormi_pick_name}({mormi_price}원)을 골랐다.",
                "goal": "아이도 먹고 싶은 메뉴를 한 개부터 세 개까지 골라 달라고 짧게 말하라.",
                "forbid": "어떤 걸 고르라고 정해주지 마라. 가격을 더하지 마라.",
            },
            "teach": "메뉴 선택",
            "input": {"mode": "menu_multi", "min": 1, "max": 3},
            "expect": {"type": "multi_pick"},
            "ladder": [],
            "aha": None,
            "over_budget": {
                "goal": "고른 메뉴를 모두 사면 용돈보다 많아진다는 걸 부드럽게 알려주고, 하나를 빼거나 다른 메뉴로 바꿔 달라고 부탁하라.",
                "forbid": "아이의 선택이 틀렸다고 말하지 마라. 무엇을 빼거나 고를지 정해주지 마라. 정확한 합계를 먼저 말하지 마라.",
            },
        },
        {
            "id": "sum_price",
            "view": {"kind": "receipt"},
            "narration": "고른 메뉴 가격을 모두 합치면 얼마인지 알려주자!",
            "ask": {
                "situation": "쟁반에 너와 아이가 고른 메뉴가 모두 놓여 있다. 너는 표시된 가격을 모두 더할 줄 모른다.",
                "goal": "고른 메뉴 가격을 모두 합치면 얼마가 되는지 모르겠다고 말하고, 계산해 달라고 부탁하라.",
                "forbid": "합계를 네가 말하지 마라. 용돈이 모자란지 남는지도 아직 말하지 마라.",
            },
            "teach": "3~4자리 수 더하기",
            "input": {"mode": "numpad", "label": "모두 얼마?", "suffix": "원"},
            "expect": {"type": "number", "key": "_sum"},   # 코드가 sums[고른것] 으로 채운다
            "ladder": [
                {
                    "view": {"kind": "receipt", "split": True},
                    "goal": "숫자가 잘 안 맞은 것 같다. 백의 자리부터가 아니라, 천 원짜리가 몇 장인지부터 같이 세어 보자고 제안하라.",
                    "forbid": "합계를 말하지 마라.",
                },
                {
                    "view": {"kind": "receipt", "split": True, "columns": True},
                    "goal": "화면에 두 가격이 자리를 맞춰 세로로 놓인다. 아랫자리부터 하나씩 같이 더해 보자고 하라.",
                    "forbid": "합계를 네 입으로 먼저 말하지 마라.",
                },
            ],
            "aha": {
                "goal": "고른 메뉴 가격을 모두 합치면 {_sum}원이라는 걸 아이 덕분에 알게 됐다고 하라. 아이의 말을 인용해 고맙다고 하라.",
                "forbid": "거스름돈 이야기는 꺼내지 마라.",
            },
        },
    ],
    "outro": {
        "goal": "용돈 안에서 살 수 있는 걸로 정했다. 혼자였으면 돈이 모자랄까 봐 무서웠을 거라고 말하고, 같이 봐줘서 고맙다고 확실하게 마무리하라.",
        "forbid": "거스름돈 이야기를 꺼내지 마라.",
    },
    "variants": stage3_variants(),
}


# ───────────────────────── 스테이지 4 — 거스름돈 계산하기 (빼기)

def stage4_variants() -> list[dict]:
    specs = [
        ["americano", "cookie"],
        ["latte", "donut"],
        ["cocoa", "cookie", "donut"],
        ["americano", "macaron", "cookie"],
        ["latte", "cookie", "donut"],
        ["juice", "cookie", "donut"],
        ["americano", "latte", "cookie"],
        ["americano", "cookie", "donut", "macaron"],
        ["lemonade", "cookie"],
        ["lemonade", "americano", "cookie"],
    ]
    out = []
    for ids in specs:
        items = menu(ids)
        total = sum(item["price"] for item in items)
        out.append({
            "order_items": items,
            "total": total,
            "price": total,
            "allowance": ALLOWANCE,
            "change": ALLOWANCE - total,
        })
    return out


STAGE4 = {
    "id": "change",
    "no": 4,
    "title": "거스름돈 계산하기",
    "concept": "빼기",
    "requires": "pay",
    "scene": "register",
    "intro": {
        "situation": "계산할 차례다. 고른 메뉴들의 합계는 {total}원이고 손에 만 원짜리 지폐 한 장({allowance}원)이 있다.",
        "goal": "만 원짜리를 내밀려는 참이라고 말하라.",
        "forbid": "거스름돈을 계산하거나 말하지 마라.",
    },
    "beats": [
        {
            "id": "change",
            "view": {"kind": "money"},
            "narration": "거스름돈을 얼마 받아야 하는지 모르미에게 알려주자!",
            "ask": {
                "situation": "고른 메뉴들의 합계 {total}원을 {allowance}원으로 낸다. 너는 거스름돈이 얼마인지 모른다.",
                "goal": "거스름돈을 얼마 받아야 하는지 모르겠다고 말하고, 알려 달라고 부탁하라.",
                "forbid": "거스름돈 액수를 네가 말하지 마라. 빼기라는 말도 먼저 꺼내지 마라.",
            },
            "teach": "빼기",
            "input": {"mode": "numpad", "label": "거스름돈은 얼마?", "suffix": "원"},
            "expect": {"type": "number", "key": "change"},
            "ladder": [
                {
                    "view": {"kind": "money", "hint": "bill"},
                    "goal": "숫자가 잘 안 맞은 것 같다. 만 원에서 주문 합계 {total}원을 빼면 얼마가 남는지, 지폐 그림을 보면서 같이 세어 보자고 제안하라.",
                    "forbid": "거스름돈 액수를 말하지 마라.",
                },
                {
                    "view": {"kind": "money", "hint": "coins"},
                    "goal": "화면에 만 원에서 주문 합계 {total}원만큼 덜어내는 그림이 나온다. 남은 돈이 얼마인지 같이 세어 보자고 하라.",
                    "forbid": "거스름돈 액수를 네 입으로 먼저 말하지 마라.",
                },
            ],
            "aha": {
                "goal": "{allowance}원에서 주문 합계 {total}원을 빼면 {change}원이 남는다는 걸 아이 덕분에 알게 됐다고 하라. 아이의 말을 인용해 고맙다고 하라.",
                "forbid": "뺄셈 규칙을 설명하지 마라.",
            },
        },
    ],
    "outro": {
        "goal": "계산을 마치고 거스름돈을 받았다. 혼자였으면 얼마를 돌려받아야 하는지 몰랐을 거라고 말하고, 같이 있어줘서 고맙다고 확실하게 마무리하라.",
        "forbid": "다음 스테이지 이야기를 꺼내지 마라.",
    },
    "variants": stage4_variants(),
}


# ───────────────────────── 스테이지 5 — 리믹스 (1~4를 한 흐름으로)

def stage5_variants() -> list[dict]:
    """네 스테이지의 변형을 하나로 합친다. 숫자는 전부 새로 뽑고 파생값은 다시 계산한다."""
    # 리믹스도 변형을 넉넉히 — 마지막 스테이지야말로 반복해서 즐기는 곳이다.
    lines = [(2, 4), (5, 1), (3, 4), (1, 3), (4, 2), (2, 5), (3, 1), (4, 5)]
    snacks = [("cookie", 3, "macaron", 4), ("donut", 4, "cookie", 2), ("macaron", 2, "donut", 5),
              ("bread", 3, "cookie", 3), ("cookie", 5, "bread", 2), ("donut", 1, "macaron", 4),
              ("macaron", 4, "bread", 3), ("bread", 2, "donut", 4)]
    pay_variants = stage3_variants()[:len(lines)]
    combos = []
    for i in range(len(lines)):
        combos.append((lines[i], snacks[i], pay_variants[i]))
    out = []
    for (left, right), (ia, a, ib, b), pay in combos:
        shorter = "left" if left < right else "right"
        out.append({
            # 스테이지 1 몫
            "left": left, "right": right, "shorter": shorter,
            "shorter_ko": "왼쪽" if shorter == "left" else "오른쪽",
            "longer_ko": "오른쪽" if shorter == "left" else "왼쪽",
            "fewer": min(left, right), "more": max(left, right),
            # 스테이지 2 몫 (리믹스는 간식 개수 형태로 통일 — 흐름이 짧아진다)
            "kind": "snack", "a": a, "b": b, "total": a + b,
            "label_a": ALL_ITEMS[ia]["name"], "label_b": ALL_ITEMS[ib]["name"], "unit": "개",
            "items_a": [{"id": ia, "name": ALL_ITEMS[ia]["name"], "icon": ALL_ITEMS[ia]["icon"]}] * a,
            "items_b": [{"id": ib, "name": ALL_ITEMS[ib]["name"], "icon": ALL_ITEMS[ib]["icon"]}] * b,
            # 스테이지 3 몫
            **pay,
        })
    return out


def stage5() -> dict:
    """리믹스 = 1·2·3·4 의 비트를 이어 붙인 한 흐름. 비트 정의는 원본을 재사용한다."""
    beats = []
    for st in (STAGE1, STAGE2, STAGE3, STAGE4):
        for b in st["beats"]:
            nb = json.loads(json.dumps(b, ensure_ascii=False))
            nb["id"] = f'{st["id"]}_{b["id"]}'
            beats.append(nb)
    return {
        "id": "remix",
        "no": 5,
        "title": "모르미랑 카페 가기",
        "concept": "실생활 수학 총정리",
        "requires": "change",
        "scene": "counter",
        "remix": True,
        "intro": {
            "situation": "오늘은 아이와 함께 카페에 가서 주문까지 끝까지 해보는 날이다.",
            "goal": "혼자서는 아직 무섭지만 오늘은 끝까지 해보고 싶다고 말하고, 같이 가 달라고 부탁하라.",
            "forbid": "숫자나 가격 이야기는 아직 꺼내지 마라.",
        },
        "beats": beats,
        "outro": {
            "goal": "카페에서 주문을 끝까지 마쳤다. 혼자 왔으면 무서웠을 텐데 끝까지 같이 있어줘서 하나도 안 무서웠다고 말하고, 진심으로 고맙다고 마무리하라.",
            "forbid": "배운 내용을 조목조목 정리하지 마라 — 고마움만 전하라.",
        },
        "variants": stage5_variants(),
    }


# ───────────────────────── 조립

def build() -> dict:
    STAGE2["variants"] = stage2_variants()
    return {
        "storyline": "cafe",
        "title": "모르미랑 카페 가기",
        "allowance": ALLOWANCE,
        "_generated_by": "scripts/build_cafe_content.py — 직접 수정하지 말고 생성기를 고칠 것",
        "achievements": [
            {"id": "help10", "need": 10, "label": "모르미를 10번 도와줬어요"},
            {"id": "help50", "need": 50, "label": "모르미를 50번 도와줬어요"},
            {"id": "help100", "need": 100, "label": "모르미를 100번 도와줬어요"},
        ],
        "stages": [STAGE1, STAGE2, STAGE3, STAGE4, stage5()],
    }


if __name__ == "__main__":
    data = build()
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    n_beats = sum(len(s["beats"]) for s in data["stages"])
    n_vars = sum(len(s["variants"]) for s in data["stages"])
    # 콘솔 인코딩(cp949)에 걸리지 않도록 ASCII 로만 보고한다.
    print(f"wrote {OUT}: {len(data['stages'])} stages / {n_beats} beats / {n_vars} variants")

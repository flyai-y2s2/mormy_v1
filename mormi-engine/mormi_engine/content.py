"""콘텐츠 로더 — 단원 JSON을 로드하고, variants 템플릿을 구체 아이템으로 치환한다.

기본 단원: unit-4su01-11.json (curriculum/4수01-11 추출본 기반으로 저작한 엔진 스키마 유닛).
환경변수 MORMI_CONTENT 로 다른 파일로 교체 가능 (예: MORMI_CONTENT=fractions.json).

variants 규칙:
  · 아이템에 "variants": [{...값들...}, ...] 가 있으면 세션 시작 시 하나가 무작위로 뽑힌다
    (선택 결과는 세션 상태 variantByItem 에 저장 — 세션 내내 같은 숫자를 유지).
  · 아이템의 모든 문자열에서 {key} 가 값으로 치환된다.
  · 문자열이 통째로 "{key}" 이면 값의 원래 타입(int 등)이 보존된다 (visual.compare 용).
  · variants 가 없는 아이템(fractions.json 등)은 그대로 반환 — 하위 호환.
"""
import json
import os
import re
from pathlib import Path
from functools import lru_cache

CONTENT_DIR = Path(__file__).parent.parent / "content"
CONTENT_FILE = os.environ.get("MORMI_CONTENT", "unit-4su01-11.json")

_PH = re.compile(r"\{(\w+)\}")


@lru_cache
def load_unit() -> dict:
    return json.loads((CONTENT_DIR / CONTENT_FILE).read_text(encoding="utf-8"))


def items() -> list[dict]:
    return load_unit()["items"]


def _fill(node, vals: dict):
    if isinstance(node, str):
        m = _PH.fullmatch(node)
        if m and m.group(1) in vals:
            return vals[m.group(1)]  # 통째 치환 — 타입 보존 (compare: ["{a}","{b}"] → [3,4])
        return _PH.sub(lambda mm: str(vals[mm.group(1)]) if mm.group(1) in vals else mm.group(0), node)
    if isinstance(node, list):
        return [_fill(x, vals) for x in node]
    if isinstance(node, dict):
        return {k: _fill(v, vals) for k, v in node.items()}
    return node


def resolve_item(it: dict, variant_idx: int | None = None) -> dict:
    variants = it.get("variants")
    if not variants:
        return it
    vals = variants[(variant_idx or 0) % len(variants)]
    return _fill({k: v for k, v in it.items() if k != "variants"}, vals)


def item_by_id(item_id: str, variant_idx: int | None = None) -> dict:
    for it in items():
        if it["id"] == item_id:
            return resolve_item(it, variant_idx)
    return resolve_item(items()[0], variant_idx)


def current_item(state) -> dict:
    """세션 상태 기준 현재 아이템 — variantByItem 에 고정된 변형으로 치환해 반환."""
    iid = state.get("itemId") or ""
    vmap = state.get("variantByItem") or {}
    return item_by_id(iid, vmap.get(iid))


def desk_cards_of(it: dict) -> list[str]:
    """책상 위 분수 카드 — TS deskCardsOf 와 동일: 분자는 shades[i] > shade > 1 순.
    (이전엔 분자를 무조건 1로 박아 '2/3 vs 2/4' 아이템에서 1/3·1/4 카드가 뜨는 버그가 있었다.)"""
    v = it["visual"]
    if v.get("cards"):  # 명시 카드가 있으면 그대로
        return v["cards"]
    shades, shade = v.get("shades"), v.get("shade")
    return [f"{(shades[i] if shades else shade) or 1}/{n}" for i, n in enumerate(v["compare"])]

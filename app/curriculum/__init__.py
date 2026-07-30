"""커리큘럼 — 과목·단원 데이터.

**컨트롤러와 프롬프트에는 어떤 과목 지식도 하드코딩하지 않는다.**
분수든 곱셈이든 도형이든, 여기에 단원 파일 하나만 추가하면 돌아가야 한다.

단원(UNIT) 스키마
-----------------
id            : 단원 식별자
title         : 사람이 읽는 이름 (리포트에 나감)
subject       : 프롬프트에 주입할 과목 이름. 예: "분수"
scope         : 해석기에게 주는 단원 요약 한 줄
misconceptions: {코드: 설명} — 해석기의 error_type enum 을 확장한다
steps         : 단계 목록 (아래)

단계(STEP) 스키마
-----------------
id, title     : 식별자와 이름
concept       : 이 단계에서 아이가 설명해야 할 것 (해석기·대사기 양쪽에 주입)
learned       : 이 단계를 통과하면 모르미가 '배우는' 문장.
                모르미는 여기에 적힌 것만 알게 된다. 절대 그 이상은 모른다.
board         : 칠판 내용. 모든 board 는 desc(칠판에 뭐가 보이는지) 를 갖는다.
ask           : 모르미가 이 단계를 물을 때의 지시문
attempt       : 아이가 막혔을 때 모르미가 먼저 내놓는 '그럴듯하게 틀린 시도'
armi          : 아이도 모르미도 막혔을 때 아르미 선생님의 고정 설명
probes        : (선택) 되묻기 카드별 단계 맞춤 내용
mormi_try     : (선택) 마지막 단계에서 모르미가 직접 해보는 카드들
"""

from . import fractions

UNITS = {u["id"]: u for u in (fractions.UNIT,)}

# 지금 데모에서 쓰는 단원. 나중에 세션 생성 시 선택하게 만든다.
DEFAULT_UNIT = fractions.UNIT["id"]


def unit(unit_id: str | None = None) -> dict:
    return UNITS[unit_id or DEFAULT_UNIT]


def step(u: dict, i: int) -> dict:
    steps = u["steps"]
    return steps[max(0, min(i, len(steps) - 1))]

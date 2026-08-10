# -*- coding: utf-8 -*-
"""전 스테이지 완주 스모크 — 엔진이 5스테이지를 끝까지 통과시키는지 확인한다.

    MORMI_MOCK=1 python scripts/playthrough.py

목 모드에서 돌리므로 발화 품질은 보지 않는다 (그건 evals/eval_run.py 몫).
여기서 보는 것: 전이가 막히지 않는가, 해금이 순서대로 열리는가, 산수 판정이 맞는가.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient  # noqa: E402

from mormi_engine.api import app  # noqa: E402
from mormi_engine import cafe  # noqa: E402

c = TestClient(app)
OK, FAIL = "  ok ", "FAIL "
problems = []


def log(ok, msg):
    line = (OK if ok else FAIL) + msg
    sys.stdout.buffer.write((line + "\n").encode("utf-8"))
    if not ok:
        problems.append(msg)


def main():
    r = c.post("/cafe/start", json={"learnerId": "playthrough"}).json()
    sid = r["sessionId"]

    def turn(**kw):
        return c.post("/cafe/turn", json={"sessionId": sid, **kw}).json()

    state = None
    for s in cafe.stages():
        sid_ = s["id"]
        out = turn(stage=sid_, viaTap=True)
        if out.get("input") == "stage_select":
            log(False, f"{sid_}: 진입 실패 (잠김?)")
            continue
        out = turn(viaTap=True)                      # 도입 → 첫 비트

        guard, tried_over = 0, False
        while out.get("input") != "stage_select" and guard < 40:
            guard += 1
            mode = out.get("input")
            view = out.get("view") or {}
            # 이 세션의 실제 변형값을 서버 상태에서 읽어 정답을 만든다.
            st = __import__("mormi_engine.api", fromlist=["CAFE_SESSIONS"]).CAFE_SESSIONS[sid]
            stage = cafe.stage_by_id(st["stageId"]) if st.get("stageId") else None
            vals = cafe._vals(st, stage) if stage else {}
            beat = stage["beats"][st["beatIdx"]] if stage and st["beatIdx"] < len(stage["beats"]) else None
            exp = (beat or {}).get("expect") or {}

            if mode == "continue":
                out = turn(viaTap=True)
            elif mode == "numpad2":
                out = turn(numbers=[vals[exp["keys"][0]], vals[exp["keys"][1]]], viaTap=True)
            elif mode == "numpad":
                if exp["key"] not in vals:
                    log(False, f"{sid_}: 합계 비트인데 고른 메뉴가 없다 (상태 꼬임)")
                    break
                out = turn(number=vals[exp["key"]], viaTap=True)
            elif mode == "choices":
                want = vals[exp["key"]]
                label = next(k for k, val in exp["map"].items() if val == want)
                out = turn(choice=label, viaTap=True)
            elif mode == "menu_pick":
                # 처음엔 일부러 비싼 걸 골라 예산 초과 경로를 지나고, 그 다음엔 살 수 있는 걸 고른다.
                if not tried_over and vals.get("over_budget"):
                    pick, tried_over = vals["over_budget"][0], True
                else:
                    pick = vals["affordable"][0]
                out = turn(pick=pick, viaTap=True)
            else:
                log(False, f"{sid_}: 알 수 없는 입력 모드 {mode}")
                break

        log(out.get("input") == "stage_select", f"{s['no']}. {s['title']} 완주 (턴 {guard})")
        state = out

    if state:
        prog = state["progress"]
        log(len(prog["cleared"]) == len(cafe.stages()),
            f"전 스테이지 클리어: {prog['cleared']}")
        log(prog["helpCount"] > 0, f"도와준 횟수 {prog['helpCount']}회")
        aw = state.get("awards") or {}
        log("helpTotal" in aw, f"누적 기록 저장됨: helpTotal={aw.get('helpTotal')}")

    rep = c.get("/cafe/report/playthrough").json()
    log(bool(rep.get("stageStats")), f"교사 리포트 스테이지 {list(rep.get('stageStats', {}))}")

    sys.stdout.buffer.write((("\n실패 %d건\n" % len(problems)) if problems else "\n전부 통과\n").encode("utf-8"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

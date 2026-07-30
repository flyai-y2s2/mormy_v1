"""모르미 — 로컬 데모 서버."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import controller, curriculum, guard, llm, prompts

# 이해 반응 카드 — 여기에만 반향(아이 핵심구 원문 포함)을 강제한다
ECHO_CARDS = {"open_react", "ask_step", "accept", "fix", "try_ok"}

STATIC = Path(__file__).parent / "static"

app = FastAPI(title="모르미")
app.mount("/static", StaticFiles(directory=STATIC), name="static")


class SayIn(BaseModel):
    session_id: str
    text: str
    manipulation: str = ""


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


@app.get("/report")
async def report_page():
    return FileResponse(STATIC / "report.html")


@app.get("/api/lesson")
async def lesson(unit_id: str | None = None):
    """오늘의 교안. 차례만 알려준다 — 개념 설명은 하지 않는다."""
    u = curriculum.unit(unit_id)
    return {
        "title": u["title"],
        "subject": u["subject"],
        "note": u.get("lesson_note") or [],
        "steps": [{"title": st["title"], "preview": st.get("preview", "")}
                  for st in u["steps"]],
    }


@app.post("/api/session")
async def start_session():
    s = controller.new_session()
    card, payload = controller.decide_opening(s)
    text, debug = await llm.speak(card, payload)
    s.transcript.append(controller.Turn("mormi", text, card))
    return {
        "session_id": s.id,
        "speaker": "mormi",
        "text": text,
        "card": card,
        "board": s.board,
        "growth": 0,
        "learned": [],
        "just_learned": [],
        "total_steps": len(s.unit["steps"]),
        "debug": debug,
        "checkpoint": s.unit["title"],
    }


@app.post("/api/say")
async def say(body: SayIn):
    s = controller.SESSIONS.get(body.session_id)
    if s is None:
        raise HTTPException(404, "세션을 찾을 수 없습니다")
    if s.ended:
        raise HTTPException(400, "이미 끝난 세션입니다")

    child_text = body.text.strip()
    auto = body.manipulation == "auto" and not child_text
    if not child_text and not body.manipulation:
        raise HTTPException(400, "빈 발화")

    if auto:
        # 자동 진행 턴 — 모르미가 칠판에서 해본 뒤 화면이 알아서 넘어간다.
        # 아이 발화가 아니므로 해석하지도, 기록하지도 않는다.
        reading = None
    else:
        s.transcript.append(
            controller.Turn("child", child_text or "(손으로 보여줌)",
                            meta={"manipulation": body.manipulation})
        )
        history = [{"speaker": t.speaker, "text": t.text} for t in s.transcript]
        reading = await llm.interpret(
            child_text,
            history,
            body.manipulation,
            concept=s.cur["concept"],
            board=prompts.describe_board(s.board),
            subject=s.unit["subject"],
            misconceptions=s.unit.get("misconceptions"),
        )
    before = len(s.badges)
    card, payload = controller.decide_next(s, reading, child_text)
    just_learned = s.badges[before:]   # 이번 턴에 모르미가 새로 배운 것

    # 위기 신호 — 대사를 LLM에 맡기지 않는다. 고정 문장 + 세션 종료 + 리포트 표시.
    if card == "crisis":
        text = guard.FALLBACK["crisis"]
        s.transcript.append(controller.Turn("mormi", text, card))
        s.ended = True
        return {
            "speaker": "mormi", "text": text, "card": card, "board": s.board,
            "growth": len(s.badges), "learned": list(s.badges),
            "total_steps": len(s.unit["steps"]), "just_learned": [],
            "ended": True, "stage": s.stage,
            "debug": {"card": card, "guard": "고정 문장 (LLM 미사용)", "reading": reading},
        }

    # 반향 규칙 — 이해 반응 카드에는 아이 핵심구를 원형 그대로 1회 포함시킨다
    if not auto and reading and card in ECHO_CARDS:
        phrase = (reading.get("key_phrase") or "").strip()
        if phrase and phrase in child_text and 2 <= len(phrase) <= 30:
            payload["echo"] = phrase

    # 직전 모르미 대사 — 같은 감탄사·말버릇 반복을 막는 재료
    payload["recent"] = [t.text for t in s.transcript if t.speaker == "mormi"][-3:]

    # 아르미의 설명은 LLM에 맡기지 않는다. 개념 설명은 정확해야 하고
    # 매번 달라질 이유가 없어서 steps.py 에 고정돼 있다.
    if card in ("armi", "recap"):
        armi = payload["armi"]
        s.transcript.append(controller.Turn("armi", armi["title"], card))
        return {
            "speaker": "armi",
            "card": card,
            "armi": armi,
            "board": s.board,
            "growth": len(s.badges),
            "learned": list(s.badges),
            "total_steps": len(s.unit["steps"]),
            "just_learned": just_learned,
            "ended": False,
            "stage": s.stage,
            "debug": {"card": card, "guard": "고정 내용 (LLM 미사용)", "reading": reading},
        }

    text, debug = await llm.speak(card, payload)
    s.transcript.append(controller.Turn("mormi", text, card))
    if card in ("close_resolved", "close_open", "close_soft", "close_bye"):
        s.ended = True

    return {
        "speaker": "mormi",
        "text": text,
        "card": card,
        "board": s.board,
        "growth": len(s.badges),
        "learned": list(s.badges),
        "total_steps": len(s.unit["steps"]),
        "just_learned": just_learned,
        "ended": s.ended,
        "stage": s.stage,
        "debug": {**debug, "reading": reading},
    }


@app.post("/api/close")
async def close(body: dict):
    s = controller.SESSIONS.get(body.get("session_id", ""))
    if s is None:
        raise HTTPException(404, "세션을 찾을 수 없습니다")
    card, payload = controller.force_close(s)
    text, debug = await llm.speak(card, payload)
    s.transcript.append(controller.Turn("mormi", text, card))
    s.ended = True
    return {"text": text, "card": card, "board": s.board, "ended": True, "debug": debug}


@app.get("/api/report/{session_id}")
async def report(session_id: str):
    s = controller.SESSIONS.get(session_id)
    if s is None:
        raise HTTPException(404, "세션을 찾을 수 없습니다")
    return JSONResponse(controller.build_report(s))

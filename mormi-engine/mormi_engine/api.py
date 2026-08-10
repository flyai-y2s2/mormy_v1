"""FastAPI — v2의 app/api/session/route.ts와 같은 계약을 제공한다.
프론트(mormi-web)는 route.ts를 이 서버로의 프록시로 바꾸기만 하면 된다.
"""
import os, random, secrets, time, uuid
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel
from .graph import GRAPH
from .state import TurnResult, GraphState
from .content import items, current_item, desk_cards_of
from .repository import get_repository

app = FastAPI(title="mormi-engine")
_ALLOWED_ORIGINS = [origin.strip() for origin in os.getenv(
    "MORMI_ALLOWED_ORIGINS", "http://localhost:8000,http://localhost:8001"
).split(",") if origin.strip()]
app.add_middleware(CORSMiddleware, allow_origins=_ALLOWED_ORIGINS,
                   allow_methods=["GET", "POST"], allow_headers=["Authorization", "Content-Type"])


@app.get("/health")
def health():
    storage = CAFE_REPOSITORY.__class__.__name__.removesuffix("Repository").lower()
    return {
        "status": "ok",
        "storage": storage,
        "llmConfigured": bool(os.getenv("ANTHROPIC_API_KEY", "").strip()),
        "teacherAccessConfigured": bool(os.getenv("MORMI_TEACHER_TOKEN", "").strip()),
    }

_CLIENT_HTML = Path(__file__).parent.parent / "test_client.html"


@app.get("/")
def client_page():
    """개발용 테스트 클라이언트 — uvicorn 띄우고 http://localhost:8000 열면 바로 대화 가능."""
    if _CLIENT_HTML.exists():
        return FileResponse(_CLIENT_HTML)
    return {"ok": True, "hint": "카페는 /cafe · 분수는 POST /session/start"}
SESSIONS: dict[str, GraphState] = {}  # v2와 동일한 인메모리 (프로토타입 한정)


def _new_state() -> GraphState:
    first = items()[0]
    # 세션마다 아이템별 변형(숫자 조합)을 하나씩 뽑아 고정 — 매 세션 다른 분수가 나온다
    variant_by_item = {it["id"]: (random.randrange(len(it["variants"])) if it.get("variants") else 0)
                       for it in items()}
    return {
        "id": uuid.uuid4().hex, "scene": "teaching", "phase": "teaching",
        "variantByItem": variant_by_item,
        "itemId": first["id"], "ladder": 2, "ladderDrops": 0, "hintUsed": False,
        "partialCount": 0, "producedFreeText": False, "answerNote": None,
        "generalizedNote": None, "exceptionCount": 0, "homeworkAsked": False,
        "homeworkTries": 0, "homeworkItemId": None, "taughtRecaps": [],
        "learnedIds": [], "carriedIds": [], "starNotes": [], "onboardStep": 0,
        "lastMormi": "", "generalizeReasked": False, "generalizeStem": None,
        "offTopicCount": 0, "profile": {}, "report": [], "startedAt": time.time(),
        "speak_muted": False,
    }


def _to_result(s: GraphState) -> TurnResult:
    it = current_item(s) if s.get("itemId") else None
    return TurnResult(
        scene=s["scene"], mood=s.get("out_mood", "idle"), mormi=s.get("out_mormi", ""),
        effects=s.get("out_effects", []), input=s.get("out_input", "mic"),
        choices=s.get("out_choices"), ladder=s["ladder"],
        starNote=s.get("out_starNote"), bubbles=s.get("out_bubbles"), wordBank=s.get("out_wordBank"),
        deskCards=desk_cards_of(it) if it else None,
        report=s.get("report", []), elapsedSec=int(time.time() - s["startedAt"]),
    )


class TurnIn(BaseModel):
    sessionId: str | None = None
    childText: str = ""
    dontKnow: bool = False
    viaTap: bool = False


@app.post("/session/start")
def start():
    s = _new_state()
    SESSIONS[s["id"]] = s
    it = current_item(s)
    s["out_mormi"] = f"오늘 학교에서 이거 배웠는데 모르겠어… {it['mormi_wrong_try']}"
    s["out_mood"] = "confident"
    s["out_input"] = "mic"
    return {"sessionId": s["id"], **_to_result(s).model_dump(exclude_none=True)}


@app.post("/session/turn")
def turn(body: TurnIn):
    s = SESSIONS.get(body.sessionId or "")
    if not s:
        return {"error": "no session"}
    s.update({"childText": body.childText, "dontKnow": body.dontKnow, "viaTap": body.viaTap,
              "speak_instruction": None, "out_effects": [], "out_choices": None,
              "out_starNote": None, "out_bubbles": None, "out_mormi_direct": None, "out_wordBank": None, "speak_muted": False})
    out: GraphState = GRAPH.invoke(s)
    SESSIONS[body.sessionId] = out
    return _to_result(out).model_dump(exclude_none=True)


# ───────────────────────── 무상태 모드 — mormi-web(v2) route.ts 프록시용
# v2 는 서버리스 대응으로 매 응답에 state 를 실어 보내고 다음 요청에서 돌려받는다.
# 이 엔드포인트는 그 방식 그대로: TS SessionState 를 받아 그래프를 돌리고
# {result: TurnResult, state: 갱신된 상태} 를 돌려준다. stream=true 면 SSE 로
# 발화 토큰(token 이벤트)을 흘리고 마지막에 done 이벤트로 결과를 보낸다.

_GS_KEYS = set(GraphState.__annotations__.keys())
_TRANSIENT = ("cls", "speak_instruction", "speak_muted", "childText", "dontKnow", "viaTap")


class EngineTurnIn(BaseModel):
    state: dict
    childText: str = ""
    dontKnow: bool = False
    viaTap: bool = False
    stream: bool = False


def _engine_run(body: EngineTurnIn) -> dict:
    raw = dict(body.state)
    s: GraphState = {k: v for k, v in raw.items() if k in _GS_KEYS}
    if (s.get("startedAt") or 0) > 1e11:  # TS 는 Date.now() 밀리초 — 엔진은 초
        s["startedAt"] = s["startedAt"] / 1000.0
    s.setdefault("startedAt", time.time())
    s.update({"childText": body.childText, "dontKnow": body.dontKnow, "viaTap": body.viaTap,
              "speak_instruction": None, "out_effects": [], "out_choices": None,
              "out_starNote": None, "out_bubbles": None, "out_mormi_direct": None, "out_wordBank": None, "speak_muted": False})
    out: GraphState = GRAPH.invoke(s)
    result = _to_result(out).model_dump(exclude_none=True)
    merged = {**raw, **{k: v for k, v in out.items() if k in _GS_KEYS}}
    if (merged.get("startedAt") or 0) < 1e11:  # TS 로 돌려줄 때는 밀리초로
        merged["startedAt"] = int(merged["startedAt"] * 1000)
    for k in list(merged):
        if k in _TRANSIENT or k.startswith("out_"):
            merged.pop(k, None)
    return {"result": result, "state": merged}


@app.post("/engine/turn")
def engine_turn(body: EngineTurnIn):
    from .llm import SINK
    if not body.stream:
        return _engine_run(body)

    import asyncio, json, queue, threading
    from sse_starlette.sse import EventSourceResponse

    q: "queue.Queue[tuple[str, object]]" = queue.Queue()

    def work():
        token = SINK.set(lambda ch: q.put(("token", ch)))
        try:
            q.put(("done", _engine_run(body)))
        except Exception as e:  # noqa: BLE001 — 프록시가 error 이벤트로 받아 처리한다
            q.put(("error", str(e)))
        finally:
            SINK.reset(token)

    threading.Thread(target=work, daemon=True).start()

    async def gen():
        loop = asyncio.get_running_loop()
        while True:
            ev, data = await loop.run_in_executor(None, q.get)
            yield {"event": ev, "data": json.dumps(data, ensure_ascii=False)}
            if ev in ("done", "error"):
                return

    return EventSourceResponse(gen())


# ───────────────────────── 카페 시나리오 (CAFE_TODO 2절)
# 엔진과 프론트를 한 폴더에서: GET /cafe 가 정적 앱을 서빙하고,
# /cafe/start · /cafe/turn 이 비트 상태머신을 돌린다.

from fastapi.staticfiles import StaticFiles          # noqa: E402
from . import cafe as cafe_engine                    # noqa: E402
from . import store                                  # noqa: E402

_CAFE_DIR = Path(__file__).parent.parent / "cafe"
CAFE_SESSIONS: dict[str, dict] = {}
CAFE_REPOSITORY = get_repository()


def _achievements() -> list[dict]:
    return cafe_engine.content().get("achievements", [])


def _with_awards(state: dict, out: dict) -> dict:
    """스테이지를 클리어했거나 세션이 닫히면 누적 기록을 저장하고 업적을 붙인다."""
    if out.get("clearedStage") or state.get("phase") == "done":
        try:
            out["awards"] = store.finish_session(
                state["learnerId"], state, _achievements(), CAFE_REPOSITORY
            )
        except OSError as e:                          # 디스크 문제로 학습을 막지 않는다
            out["awards"] = {"error": str(e)}
    return out


class CafeStartIn(BaseModel):
    learnerId: str = "guest"
    name: str = ""            # 아이 이름 — 모르미가 이름으로 부른다 (성별 짐작 호칭 대신)
    theme: str = "cafe"       # 지금은 카페 하나. 마트·편의점 등으로 확장할 자리.


class CafeTurnIn(BaseModel):
    sessionId: str
    state: dict | None = None
    stage: str | None = None
    numbers: list[int] | None = None
    number: int | None = None
    choice: str | None = None
    pick: str | None = None
    picks: list[str] | None = None
    text: str = ""
    dontKnow: bool = False
    viaTap: bool = False


@app.post("/cafe/start")
def cafe_start(body: CafeStartIn):
    state, out = cafe_engine.start(body.learnerId, body.name)
    # 지난 기록에서 해금 상태를 이어받는다 (숙제로 며칠에 나눠 해도 진행이 남는다).
    rec = store.load(body.learnerId, CAFE_REPOSITORY)
    state["unlocked"] = sorted(set(state["unlocked"]) | set(rec.get("unlocked", [])),
                               key=lambda i: [s["id"] for s in cafe_engine.stages()].index(i))
    state["cleared"] = [c for c in rec.get("cleared", [])]
    state["_savedHelp"] = 0
    CAFE_SESSIONS[state["id"]] = state
    CAFE_REPOSITORY.create_session(state["id"], body.learnerId, state)
    out = cafe_engine._out(state, out["mormi"], input_mode="stage_select")
    out["awards"] = {"helpTotal": rec.get("helpTotal", 0),
                     "helpThisMonth": rec.get("byMonth", {}).get(time.strftime("%Y-%m"), 0),
                     "earned": [a for a in _achievements() if a["need"] <= rec.get("helpTotal", 0)],
                     "newAchievements": []}
    return {"sessionId": state["id"], "state": state, **out}


@app.post("/cafe/turn")
def cafe_turn(body: CafeTurnIn):
    state = CAFE_REPOSITORY.load_session(body.sessionId)
    if not state and body.state and body.state.get("id") == body.sessionId:
        state = body.state
        CAFE_REPOSITORY.create_session(body.sessionId, state.get("learnerId", "guest"), state)
    if not state:
        raise HTTPException(status_code=404, detail={
            "code": "session_expired",
            "message": "세션이 끝났어요. 이름부터 다시 시작해 주세요.",
        })
    inp = body.model_dump(exclude={"sessionId", "state"})
    state, out = cafe_engine.turn(state, inp)
    CAFE_SESSIONS[body.sessionId] = state
    CAFE_REPOSITORY.save_session(body.sessionId, state)
    return {"state": state, **_with_awards(state, out)}


# 테마 = 하나의 스토리라인. 지금은 카페만 완성돼 있고, 마트·편의점은 같은 비트 구조로
# content/{theme}.json 을 추가하면 열린다 (엔진은 이미 테마 무관하게 동작한다).
THEMES = [
    {"id": "cafe", "title": "카페 가기", "sub": "줄 서기 · 메뉴 · 계산 · 거스름돈",
     "icon": "latte", "ready": True},
    {"id": "mart", "title": "마트 가기", "sub": "물건 담기 · 무게 · 계산", "icon": "cookie", "ready": False},
    {"id": "bus", "title": "버스 타기", "sub": "요금 · 정류장 세기", "icon": "coins", "ready": False},
]


@app.get("/cafe/themes")
def cafe_themes():
    return {"themes": THEMES}


@app.get("/cafe/report/{learner_id}")
def cafe_report(learner_id: str, authorization: str | None = Header(default=None)):
    """교사·부모용 기록 — 아이가 쓴 원문 그대로 + 스테이지별 막힌 지점."""
    expected = os.getenv("MORMI_TEACHER_TOKEN", "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="teacher access is not configured")
    supplied = authorization.removeprefix("Bearer ").strip() if authorization else ""
    if not secrets.compare_digest(supplied, expected):
        raise HTTPException(status_code=401, detail="teacher authorization required")
    return store.teacher_report(learner_id, CAFE_REPOSITORY)


@app.get("/cafe")
def cafe_page():
    idx = _CAFE_DIR / "index.html"
    return FileResponse(idx) if idx.exists() else {"error": "cafe/index.html 없음"}


@app.get("/teacher")
def teacher_page():
    idx = _CAFE_DIR / "teacher.html"
    return FileResponse(idx) if idx.exists() else {"error": "cafe/teacher.html 없음"}


@app.get("/cafe/assets/queue-scene.js")
def cafe_queue_scene_js():
    return FileResponse(_CAFE_DIR / "queue-scene.js", media_type="text/javascript")


@app.get("/cafe/assets/queue-scene.css")
def cafe_queue_scene_css():
    return FileResponse(_CAFE_DIR / "queue-scene.css", media_type="text/css")


@app.get("/cafe/assets/cafe-scenes.js")
def cafe_scenes_js():
    return FileResponse(_CAFE_DIR / "cafe-scenes.js", media_type="text/javascript")


@app.get("/cafe/assets/cafe-scenes.css")
def cafe_scenes_css():
    return FileResponse(_CAFE_DIR / "cafe-scenes.css", media_type="text/css")


if _CAFE_DIR.exists():
    # /cafe/assets/... 로 이미지·스크립트를 서빙 (GPT 이미지 에셋이 들어갈 자리)
    app.mount("/cafe/assets", StaticFiles(directory=str(_CAFE_DIR / "assets")), name="cafe-assets")

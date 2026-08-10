"""무상태 /engine/turn 검증 — v2 route.ts 프록시 계약.

  · TS SessionState(밀리초 startedAt, profile 등 엔진이 모르는 필드 포함)를 받아
    그래프를 돌리고, 알 수 없는 필드는 보존한 채 상태를 돌려준다
  · startedAt 은 ms 로 되돌려준다 (TS Date.now() 기준 유지)
  · SSE 모드는 done 이벤트로 같은 페이로드를 보낸다
"""
import json
import time
from unittest.mock import patch
from fastapi.testclient import TestClient
from mormi_engine.api import app

client = TestClient(app)


def ts_state(**over):
    """v2 startSession 이 만드는 상태의 축약본 — 필드명 TS 와 동일."""
    s = {
        "id": "ts-session", "scene": "teaching", "phase": "teaching",
        "itemId": "frac-unit-compare", "ladder": 2, "ladderDrops": 0, "hintUsed": False,
        "partialCount": 0, "producedFreeText": False, "answerNote": None,
        "generalizedNote": None, "exceptionCount": 0, "homeworkAsked": False,
        "homeworkTries": 0, "homeworkItemId": None, "taughtRecaps": [], "learnedIds": [],
        "carriedIds": [], "starNotes": [], "onboardStep": 99, "lastMormi": "1/3이랑 1/4 중에 뭐가 더 커?",
        "generalizeReasked": False, "generalizeStem": None, "offTopicCount": 0,
        "profile": {"childName": "재용", "mormiName": "모르미", "cover": "star"},  # 엔진이 모르는 구조
        "report": [], "startedAt": int(time.time() * 1000),  # TS Date.now() — 밀리초
    }
    s.update(over)
    return s


def call_engine(state, text, label, generalized=False, note="", stream=False):
    fake = {"label": label, "reason": "t", "generalized": generalized, "note": note}
    with patch("mormi_engine.llm.call_json", return_value=fake), \
         patch("mormi_engine.llm.stream_speak", return_value="(발화 목)"):
        return client.post("/engine/turn", json={
            "state": state, "childText": text, "dontKnow": False, "viaTap": False, "stream": stream})


def test_engine_turn_roundtrip_preserves_ts_fields():
    r = call_engine(ts_state(), "이쪽이 커", "옳은_가르침", note="조각이 작아진다").json()
    assert r["result"]["scene"] == "teaching"
    assert r["result"]["input"] == "blocks"              # 일반화 되물음 — 낱말 카드 제공
    assert r["result"]["wordBank"]                       # 문장 조립 재료
    st = r["state"]
    assert st["phase"] == "generalize"
    assert st["profile"]["childName"] == "재용"          # 엔진이 모르는 필드 보존
    assert st["startedAt"] > 1e11                        # ms 로 반환
    assert r["result"]["elapsedSec"] < 60                # ms→s 변환이 잘못되면 음수/거대값
    assert "cls" not in st and "speak_instruction" not in st
    assert not any(k.startswith("out_") for k in st)


def test_engine_turn_continues_across_roundtrips():
    r = call_engine(ts_state(), "이쪽이 커", "옳은_가르침", note="조각이 작아진다").json()
    r = call_engine(r["state"], "분모가 클수록 작아져", "옳은_가르침",
                    generalized=True, note="분모가 클수록 작아진다").json()
    assert r["result"]["input"] == "continue"
    assert r["result"]["starNote"] == "분모가 클수록 작아진다"
    assert len(r["state"]["starNotes"]) == 1


def test_engine_turn_sse_done_event():
    fake = {"label": "옳은_가르침", "reason": "t", "generalized": True, "note": "규칙이야 규칙"}
    with patch("mormi_engine.llm.call_json", return_value=fake), \
         patch("mormi_engine.llm.stream_speak", return_value="(발화 목)"):
        with client.stream("POST", "/engine/turn", json={
                "state": ts_state(), "childText": "분모가 클수록 작아져",
                "dontKnow": False, "viaTap": False, "stream": True}) as res:
            body = "".join(res.iter_text())
    assert "event: done" in body
    payload = next(l for l in body.splitlines() if l.startswith("data:") and '"result"' in l)
    data = json.loads(payload[5:])
    assert data["result"]["mormi"] == "(발화 목)"
    assert data["state"]["phase"] in ("continue", "generalize")

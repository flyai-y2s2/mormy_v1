# -*- coding: utf-8 -*-
"""계정 기반 누적 기록 저장소 — 업적과 교사용 세션 기록.

프로토타입 한정으로 로컬 JSON 파일에 쌓는다 (계정당 파일 하나).
세션이 끝나도 남아야 하는 것만 여기에 둔다:
  · helpTotal / byMonth — "이번 달에 모르미를 100번 도와줬다" 식 업적의 근거
  · cleared             — 해금 상태 (다음에 들어오면 이어서)
  · sessions            — 교사용 기록. **아이가 쓴 원문을 그대로 보존한다.**

등급을 매기지 않는다. "어느 단계에서 막혔는지"가 기록의 목적이다.
"""
import json
import os
import tempfile
import time
from pathlib import Path

DATA_DIR = Path(os.environ.get("MORMI_DATA_DIR", Path(__file__).parent.parent / "data" / "learners"))

MAX_SESSIONS = 50  # 계정당 보관할 최근 세션 수


def _path(learner_id: str) -> Path:
    safe = "".join(c for c in (learner_id or "guest") if c.isalnum() or c in "-_")[:64] or "guest"
    return DATA_DIR / f"{safe}.json"


def load(learner_id: str, repository=None) -> dict:
    if repository is not None:
        return repository.load_record(learner_id)
    p = _path(learner_id)
    if not p.exists():
        return {"learnerId": learner_id, "helpTotal": 0, "byMonth": {},
                "cleared": [], "unlocked": [], "sessions": []}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        # 파일이 깨졌어도 학습을 막지 않는다 — 빈 기록으로 이어간다.
        return {"learnerId": learner_id, "helpTotal": 0, "byMonth": {},
                "cleared": [], "unlocked": [], "sessions": []}


def _save(learner_id: str, rec: dict, repository=None) -> None:
    if repository is not None:
        repository.save_record(learner_id, rec)
        return
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    p = _path(learner_id)
    # 원자적 교체 — 쓰다 죽어도 기존 기록이 깨지지 않는다.
    fd, tmp = tempfile.mkstemp(dir=str(DATA_DIR), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def finish_session(learner_id: str, state: dict, achievements: list[dict], repository=None) -> dict:
    """세션 종료(또는 스테이지 클리어)마다 호출 — 누적치를 갱신하고 새 업적을 돌려준다."""
    rec = load(learner_id, repository)
    month = time.strftime("%Y-%m")

    prev_total = rec.get("helpTotal", 0)
    prev_month = rec.get("byMonth", {}).get(month, 0)
    gained = max(0, state.get("helpCount", 0) - state.get("_savedHelp", 0))

    rec["helpTotal"] = prev_total + gained
    rec.setdefault("byMonth", {})[month] = prev_month + gained
    rec["cleared"] = sorted(set(rec.get("cleared", [])) | set(state.get("cleared", [])))
    rec["unlocked"] = sorted(set(rec.get("unlocked", [])) | set(state.get("unlocked", [])))

    sess = {
        "sessionId": state.get("id"),
        "at": time.strftime("%Y-%m-%d %H:%M"),
        "durationSec": int(time.time() - state.get("startedAt", time.time())),
        "helpCount": state.get("helpCount", 0),
        "cleared": state.get("cleared", []),
        "safetyCount": state.get("safetyCount", 0),
        "log": state.get("log", []),          # 원문 입력 포함 — 교사 화면이 그대로 보여준다
    }
    rec.setdefault("sessions", [])
    rec["sessions"] = [s for s in rec["sessions"] if s.get("sessionId") != sess["sessionId"]]
    rec["sessions"].append(sess)
    rec["sessions"] = rec["sessions"][-MAX_SESSIONS:]

    _save(learner_id, rec, repository)
    state["_savedHelp"] = state.get("helpCount", 0)

    # 이번 저장으로 새로 달성한 업적만 추린다 (누적 기준).
    return {
        "helpTotal": rec["helpTotal"],
        "helpThisMonth": rec["byMonth"][month],
        "newAchievements": [a for a in achievements
                            if prev_total < a["need"] <= rec["helpTotal"]],
        "earned": [a for a in achievements if a["need"] <= rec["helpTotal"]],
    }


def teacher_report(learner_id: str, repository=None) -> dict:
    """교사·부모용 열람 데이터 — 등급이 아니라 '어디서 막혔는지' 중심."""
    rec = load(learner_id, repository)
    stage_stats: dict[str, dict] = {}
    for s in rec.get("sessions", []):
        for e in s.get("log", []):
            sid = e.get("stage")
            if not sid:
                continue
            st = stage_stats.setdefault(sid, {"attempts": 0, "wrong": 0, "ladder": 0,
                                              "passed": 0, "cleared": 0, "overBudget": 0})
            ev = e.get("event")
            if ev == "correct":
                st["attempts"] += e.get("attempts", 1)
            elif ev == "wrong":
                st["wrong"] += 1
            elif ev == "ladder":
                st["ladder"] += 1
            elif ev == "passed_without_answer":
                st["passed"] += 1
            elif ev == "stage_clear":
                st["cleared"] += 1
            elif ev == "over_budget":
                st["overBudget"] += 1

    for sid, st in stage_stats.items():
        # 성취도 구분: 보충 필요 / 개념은 아는데 문제 해결이 약함 / 완료
        if st["passed"] > 0 or st["ladder"] >= 3:
            st["level"] = "보충 필요"
        elif st["wrong"] > 0 or st["ladder"] > 0:
            st["level"] = "개념은 아는데 문제 해결이 약함"
        elif st["cleared"] > 0:
            st["level"] = "완료"
        else:
            st["level"] = "진행 중"

    return {
        "learnerId": rec.get("learnerId", learner_id),
        "helpTotal": rec.get("helpTotal", 0),
        "byMonth": rec.get("byMonth", {}),
        "cleared": rec.get("cleared", []),
        "stageStats": stage_stats,
        "sessions": list(reversed(rec.get("sessions", []))),   # 최신 순
    }

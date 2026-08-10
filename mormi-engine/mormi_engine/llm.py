"""역할별 Claude 호출 — 발화(speaker)·판정(classifier)·리포트(reporter)의 유일한 LLM 접점.

계약 (호출부가 기대하는 시그니처 — 바꾸지 말 것):
  · call_json(role, prompt)  → dict   (graph.classify, cafe 안전망 분류기)
  · stream_speak(prompt)     → str    (graph.speak, cafe.speak)
  · SINK                     ContextVar — 스트리밍 토큰 싱크 (api.py 의 SSE 프록시가 set)
  · MOCK                     bool     — MORMI_MOCK=1 이면 LLM 없이 목 발화 (평가 하네스가 검사)

MORMI_MOCK=1 은 개발/테스트 전용이다. 엔진 전이(상태머신·판정)만 확인할 때 쓰고,
발화 품질 평가(evals/eval_run.py)는 목 모드에서 실행을 거부한다.

모델 선택: 발화는 짧다(40~50자). 사고(thinking)는 이 길이에서 순수 지연이므로 꺼서
아이가 기다리지 않게 한다 — Sonnet 5 는 thinking 미지정 시 adaptive 가 기본이라
명시적으로 disabled 를 넘겨야 한다. 샘플링 파라미터(temperature 등)는 Sonnet 5 에서
거부되므로 아예 넘기지 않는다. 말투의 변주는 지시문과 대화 맥락이 만든다.
"""
import json
import os
import re
from contextvars import ContextVar

MOCK = os.environ.get("MORMI_MOCK") == "1"

# 스트리밍 토큰 싱크 — api.py 가 SSE 응답마다 set 하고, stream_speak 가 토큰마다 호출한다.
SINK: ContextVar = ContextVar("mormi_speak_sink", default=None)

CONFIG = {
    "classifier": {"model": "claude-sonnet-5", "max_tokens": 512},
    "speaker": {"model": "claude-sonnet-5", "max_tokens": 300},
    "reporter": {"model": "claude-sonnet-5", "max_tokens": 2048},
}

# 발화·판정 모두 짧고 정형이라 낮은 effort 로 충분하다 (지연·비용 절감).
_LOW_EFFORT = {"effort": "low"}
_NO_THINKING = {"type": "disabled"}

_client = None


def _get_client():
    """지연 초기화 — MORMI_MOCK=1 개발 모드에서는 API 키 없이도 임포트가 되어야 한다."""
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic(max_retries=5)
    return _client


def call(role: str, prompt: str, system: str | None = None) -> str:
    cfg = CONFIG[role]
    kwargs = {
        "model": cfg["model"],
        "max_tokens": cfg["max_tokens"],
        "thinking": _NO_THINKING,
        "output_config": _LOW_EFFORT,
        "messages": [{"role": "user", "content": prompt}],
    }
    if system:
        kwargs["system"] = system
    msg = _get_client().messages.create(**kwargs)
    if msg.stop_reason == "refusal":
        raise RuntimeError(f"[{role}] 모델이 응답을 거절")
    return "".join(b.text for b in msg.content if b.type == "text").strip()


def call_json(role: str, prompt: str) -> dict:
    """JSON 판정 호출. 목 모드에서는 '문제 없음' 쪽으로 판정해 전이를 막지 않는다."""
    if MOCK:
        return {"label": "옳은_가르침", "generalized": False, "note": "", "reason": "(목)",
                "flag": False, "kind": "none"}
    raw = call(role, prompt + "\n\nJSON만 출력하라. 다른 텍스트 금지.")
    raw = re.sub(r"```json|```", "", raw).strip()
    m = re.search(r"\{.*\}", raw, re.S)
    try:
        return json.loads(m.group(0) if m else raw)
    except json.JSONDecodeError:
        return {"label": "무응답", "reason": "JSON 파싱 실패", "flag": False, "kind": "none"}


def stream_speak(prompt: str) -> str:
    """모르미 발화 — 토큰을 SINK 로 흘리며 전체 문자열을 돌려준다."""
    if MOCK:
        return "(목 발화)"
    cfg = CONFIG["speaker"]
    sink = SINK.get()
    chunks: list[str] = []
    with _get_client().messages.stream(
        model=cfg["model"],
        max_tokens=cfg["max_tokens"],
        thinking=_NO_THINKING,
        output_config=_LOW_EFFORT,
        messages=[{"role": "user", "content": prompt}],
    ) as s:
        for t in s.text_stream:
            chunks.append(t)
            if sink:
                sink(t)
    return "".join(chunks).strip()

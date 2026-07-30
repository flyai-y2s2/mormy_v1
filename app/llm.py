"""Claude API 호출 — 해석기와 대사 생성기.

모델은 .env 의 MORMI_MODEL 로 바꿀 수 있다. 기본값은 claude-opus-4-8.

모델별 주의:
  · Opus 4.7/4.8/5 계열: temperature/top_p/top_k 를 보내면 400 — 안 쓴다.
    thinking 을 생략하면 사고 없이 바로 답한다(4.8까지). 대사가 짧아 이게 맞다.
    `output_config.effort` 지원 — 짧은 분류·대사 작업이라 low 로 지연을 줄인다.
  · Sonnet 4.5 등 구형: effort 미지원 → _model_extras 가 자동으로 뺀다.
  · 해석기는 **강제 도구 호출**로 구조화한다 — 모든 모델에서 동작하는 방식이다.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from anthropic import AsyncAnthropic

from . import guard, prompts

# 프로젝트 루트의 .env 를 읽는다. (환경변수가 이미 있으면 그쪽을 우선)
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # dotenv 없이도 환경변수로 동작
    pass

ENV_PATH = Path(__file__).resolve().parent.parent / ".env"
MODEL = os.getenv("MORMI_MODEL", "claude-opus-4-8")

# effort 파라미터를 지원하는 모델들 (Opus 4.6+, Sonnet 4.6+, Opus/Sonnet 5, Fable)
_EFFORT_MODELS = ("opus-4-6", "opus-4-7", "opus-4-8", "opus-5",
                  "sonnet-4-6", "sonnet-5", "fable")


def _model_extras() -> dict:
    """모델이 지원하면 effort=low — 아이는 5초를 못 기다린다."""
    if any(k in MODEL for k in _EFFORT_MODELS):
        return {"output_config": {"effort": "low"}}
    return {}

_client: AsyncAnthropic | None = None


def _reload_env() -> None:
    """서버를 띄운 뒤에 .env 에 키를 넣어도 재시작 없이 반영되도록 다시 읽는다."""
    global MODEL
    try:
        from dotenv import load_dotenv

        load_dotenv(ENV_PATH, override=True)
        MODEL = os.getenv("MORMI_MODEL") or MODEL
    except ImportError:
        pass


def client() -> AsyncAnthropic:
    global _client
    if _client is None:
        if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")):
            _reload_env()
        if not (os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN")):
            raise RuntimeError(
                f"ANTHROPIC_API_KEY 가 비어 있습니다.\n"
                f"  {ENV_PATH}\n"
                f"  이 파일에 ANTHROPIC_API_KEY=sk-ant-... 형태로 넣어주세요."
            )
        _client = AsyncAnthropic()
    return _client


class RefusalError(Exception):
    def __init__(self, category=None):
        self.category = category
        super().__init__(f"모델이 요청을 거절했습니다 (category={category})")


def _guard_refusal(response) -> None:
    """refusal 은 content 를 읽기 전에 확인한다."""
    if getattr(response, "stop_reason", None) == "refusal":
        raise RefusalError(getattr(getattr(response, "stop_details", None), "category", None))


def _text_of(response) -> str:
    _guard_refusal(response)
    return "".join(b.text for b in response.content if b.type == "text").strip()


# ---------------------------------------------------------------------------
# 1) 해석기 — 아이가 무엇을 주장했는지 구조화
#    강제 도구 호출로 스키마를 받아낸다 (모든 모델에서 동작)
# ---------------------------------------------------------------------------

_OBSERVE_TOOL = {
    "name": "record_observation",
    "description": "아이가 분수를 설명한 말을 관찰 기록으로 남긴다. 반드시 이 도구를 호출해야 한다.",
    "input_schema": prompts.INTERPRET_SCHEMA,
}

_FALLBACK_READING = {
    "claim": "",
    "answer": "",
    "error_type": "unclear",
    "representation": "unknown",
    "reasoning": "none",
    "language": "minimal",
    "needs_clarification": True,
    "unclear_part": "아이 말을 해석하지 못했습니다",
}


async def interpret(
    child_text: str,
    history: list[dict],
    manipulation: str = "",
    concept: str = "",
    board: str = "",
    subject: str = "",
    misconceptions: dict | None = None,
) -> dict:
    """아이 발화 + 조작 로그를 구조화된 관찰로 바꾼다.

    현재 단계의 개념과 칠판 내용을 반드시 함께 넘긴다. 이게 없으면
    맞는 설명도 unclear 로 오판정해서 되묻기가 남발된다.
    """
    head = []
    if subject:
        head.append(f"[과목] {subject}")
    if misconceptions:
        head.append("[알려진 오개념] " + ", ".join(
            f"{k} = {v}" for k, v in misconceptions.items()))
    if concept:
        head.append(f"[현재 개념] {concept}")
    if board:
        head.append(f"[칠판에 보이는 것] {board}")

    user = f'아이가 방금 한 말:\n"{child_text}"'
    if manipulation:
        user += f"\n\n아이가 화면에서 한 조작:\n{manipulation}"
    if history:
        prior = "\n".join(f"- {h['speaker']}: {h['text']}" for h in history[-6:])
        user = f"지금까지의 대화:\n{prior}\n\n{user}"
    if head:
        user = "\n".join(head) + "\n\n" + user

    try:
        resp = await client().messages.create(
            model=MODEL,
            max_tokens=1200,
            **_model_extras(),
            system=[
                {
                    "type": "text",
                    "text": prompts.INTERPRET_SYSTEM,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            tools=[_OBSERVE_TOOL],
            tool_choice={"type": "tool", "name": "record_observation"},
            messages=[{"role": "user", "content": user}],
        )
        _guard_refusal(resp)
        for block in resp.content:
            if block.type == "tool_use":
                data = dict(_FALLBACK_READING)
                data.update(block.input if isinstance(block.input, dict) else {})
                return data
        # 도구를 안 불렀다면 텍스트에서 JSON 이라도 건져본다
        raw = _text_of(resp)
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            data = dict(_FALLBACK_READING)
            data.update(json.loads(raw[start : end + 1]))
            return data
        return dict(_FALLBACK_READING)
    except RefusalError:
        return dict(_FALLBACK_READING)
    except Exception as exc:  # noqa: BLE001 — 데모 중 예외로 죽지 않게
        print(f"[interpret] 실패: {exc}")
        return dict(_FALLBACK_READING)


# ---------------------------------------------------------------------------
# 2) 대사 생성기 — 컨트롤러의 결정을 모르미 말투로만 옮긴다
# ---------------------------------------------------------------------------


async def speak(card: str, payload: dict) -> tuple[str, dict]:
    """(대사, 디버그정보). 판정 금지 위반 시 재생성, 2회 실패하면 안전 문장."""
    directive = prompts.build_directive(card, payload)
    debug = {"card": card, "model": MODEL, "attempts": [], "guard": "pass"}

    for _ in range(2):
        try:
            resp = await client().messages.create(
                model=MODEL,
                max_tokens=400,
                **_model_extras(),
                system=[
                    {
                        "type": "text",
                        "text": prompts.MORMI_SYSTEM,
                        "cache_control": {"type": "ephemeral"},
                    }
                ],
                messages=[{"role": "user", "content": directive}],
            )
            text = guard.clean(_text_of(resp))
        except RefusalError as exc:
            debug["guard"] = f"refusal({exc.category}) → 안전 문장"
            return guard.FALLBACK.get(card, guard.FALLBACK["clarify"]), debug
        except Exception as exc:  # noqa: BLE001
            print(f"[speak] 실패: {exc}")
            debug["guard"] = "api_error → 안전 문장"
            return guard.FALLBACK.get(card, guard.FALLBACK["clarify"]), debug

        ok, why = guard.check(text, card)
        # 반향 규칙 검증 — 아이 핵심구가 원형 그대로 들어갔는가 (문자열 포함 체크)
        echo = payload.get("echo")
        if ok and echo and echo not in text:
            ok, why = False, f"반향 누락: '{echo}'"
        debug["attempts"].append({"text": text, "ok": ok, "why": why})
        if ok:
            return text, debug

        # 판정이 새어나왔다. 경고를 붙여 한 번 더 시도한다.
        directive += (
            f"\n\n[경고] 직전 시도가 규칙을 위반했다 ({why}). "
            "판정하는 말은 절대 쓰지 마라. 네 상태 보고와 부탁만 하라."
        )

    debug["guard"] = "2회 실패 → 안전 문장 대체"
    return guard.FALLBACK.get(card, guard.FALLBACK["clarify"]), debug

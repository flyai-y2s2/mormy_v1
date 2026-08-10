"""세션 상태 — TS SessionState(orchestrator.ts L194~236)의 1:1 이식.

필드명은 TS와 동일하게 유지한다(패리티 테스트에서 상태 스냅샷을 직접 비교하기 위함).
TurnResult는 pydantic 모델 + camelCase 별칭으로 v2 프론트 계약을 그대로 지킨다.
"""
from typing import Literal, Optional, TypedDict
from pydantic import BaseModel, Field

Scene = Literal["onboarding", "room", "unit_select", "dictionary", "teaching", "closing"]
Phase = Literal["teaching", "reconfirm", "reteach", "generalize", "homework", "continue", "closing", "done"]
Mood = Literal["idle", "confident", "puzzled", "aha", "shy", "happy"]
InputMode = Literal["button", "cards", "mic", "choices", "blocks", "stamp", "continue", "covers", "none"]
ClsLabel = Literal["옳은_가르침", "부분_가르침", "오답", "오개념_동조", "모름", "무응답", "무관_장난"]

HARD_LIMIT_SEC = 300  # TS L~ (5분 상한)


class Note(TypedDict):
    text: str
    coauthored: bool


class ReportEntry(BaseModel):
    grade: Literal["최우선", "높음", "중간", "낮음"]
    note: str


class StarNote(BaseModel):
    text: str
    concept: str
    coauthored: Optional[bool] = None


class Classification(BaseModel):
    label: ClsLabel
    reason: str = ""
    generalized: Optional[bool] = None
    note: Optional[str] = None  # 분류기가 질문 맥락과 합친 완결 문장 (noteOf)


class GraphState(TypedDict, total=False):
    # ── SessionState 이식 (TS L194) ──
    id: str
    scene: Scene
    phase: Phase
    itemId: Optional[str]
    variantByItem: dict  # 아이템별 콘텐츠 변형 인덱스 — 세션 시작 시 뽑아 세션 내내 고정
    ladder: int
    ladderDrops: int
    hintUsed: bool
    partialCount: int
    producedFreeText: bool
    answerNote: Optional[Note]
    generalizedNote: Optional[Note]
    exceptionCount: int
    homeworkAsked: bool
    homeworkTries: int
    homeworkItemId: Optional[str]
    taughtRecaps: list[str]
    learnedIds: list[str]
    carriedIds: list[str]
    starNotes: list[dict]
    onboardStep: int
    lastMormi: str
    generalizeReasked: bool
    generalizeStem: Optional[str]
    generalizeScaffolded: bool  # 일반화 사다리 하강(마중물+블록)을 이미 내줬는가
    offTopicCount: int
    profile: dict
    report: list[dict]
    startedAt: float

    # ── 턴 입력 (processTurn 인자) ──
    childText: str
    dontKnow: bool
    viaTap: bool

    # ── 턴 중간 산출 (노드 간 전달) ──
    cls: Optional[dict]              # Classification
    speak_instruction: Optional[str]  # 순수 핸들러가 만들고 speak 노드가 소비
    speak_muted: bool

    # ── 턴 출력 (finalize가 TurnResult로 조립) ──
    out_mood: Mood
    out_mormi: str
    out_mormi_direct: Optional[str]  # 결정형 발화 — speak_muted 시 speak 대신 이 텍스트 사용
    out_effects: list[dict]
    out_input: InputMode
    out_choices: Optional[list[str]]
    out_starNote: Optional[str]
    out_bubbles: Optional[list[str]]
    out_wordBank: Optional[list[str]]  # blocks 입력용 낱말 카드 — 아이가 눌러서 문장을 조립


class TurnResult(BaseModel):
    """v2 프론트 계약 (orchestrator.ts L59~91). 필드명 camelCase 그대로 유지."""
    scene: Scene
    mood: Mood
    mormi: str
    effects: list[dict] = Field(default_factory=list)
    input: InputMode
    choices: Optional[list[str]] = None
    prepCard: Optional[list[str]] = None
    ladder: int = 0
    starNote: Optional[str] = None
    wordBank: Optional[list[str]] = None  # input=blocks 일 때 낱말 카드
    cover: Optional[str] = None
    mormiName: Optional[str] = None
    childName: Optional[str] = None
    bubbles: Optional[list[str]] = None
    pastNotes: Optional[list[dict]] = None
    deskCards: Optional[list[str]] = None
    prepVisual: Optional[dict] = None
    report: list[ReportEntry] = Field(default_factory=list)
    elapsedSec: int = 0

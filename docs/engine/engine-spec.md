# 모르미 엔진 사양 (engine-spec.md)

## 0. 분리 원칙 — 이 문서의 전부

엔진은 **단원을 모른다.** 엔진 소스 어디에도 "분수", "분모", "피자", "받아올림" 같은
교과 어휘가 등장하지 않는다. 엔진이 아는 것은 오직 구조다:

> "체크포인트가 있고, 체크포인트에는 오개념이 있고, 오개념에는 오답 규칙과
> 되묻기 3종이 있고, 사다리 단계마다 교보재가 있다."

그 내용물이 무엇인지는 콘텐츠 팩(YAML)이 결정한다.

**분리 판별 테스트 (CI에 넣는다):**
- 엔진 린트: 엔진 소스를 스캔해 로드된 팩의 `vocabulary` 목록에 있는 토큰이
  하나라도 발견되면 빌드 실패.
- 팩 린트: 팩 파일에 실행 가능한 로직(조건문·수식 코드)이 있으면 로드 거부.
  팩은 데이터만 담는다. (`error_rule`은 엔진에 등록된 규칙 타입의 **이름과
  파라미터**만 참조한다.)
- 2팩 증명: 받아올림 팩을 꽂을 때 엔진 코드 변경이 1줄이라도 발생하면
  그 지점이 숨은 하드코딩이다. 분수 팩 70% 시점에 받아올림 팩을 조기 투입한다.

## 1. 전체 플로우

```
빌드 타임                          런타임
─────────                        ─────────
교과서·성취기준·오개념 문헌            아이 발화/터치
    │                                │
    ▼                                ▼
[팩 컴파일러]                    [장난 분류기] ── C(위기) → 어른 연계
 LLM 초안 생성                       │ A/B/정상
 + 교사 검수 게이트                    ▼
    │                            [판정기(LLM 저지)]
    ▼                                │ 체크포인트 상태 갱신
콘텐츠 팩(YAML) ──── 로드 ────▶  [시나리오 플래너(결정론)]
                                     │ TurnPlan 산출
                                     ▼
                                 [발화 생성기(LLM)] + [렌더러(결정론)]
                                     │
                                     ▼
                                 [가드레일 검증기] → TTS/화면
```

역할 한 줄 요약: **판단은 플래너(결정론), 표현은 생성기(LLM), 검증은 가드레일.**
LLM의 재량은 말투에만 있고, 무엇을 모르는지·무엇을 틀리는지에는 없다.

## 2. 모듈별 사양

### 2.1 팩 로더 & 린터
- 입력: 팩 YAML. 출력: 검증된 팩 객체 or 거부 사유.
- 검증: 스키마 준수 / 오개념 없는 체크포인트 금지 / 오개념마다 probes 3종 필수 /
  pass_expressions 3개 이상 / ladder_materials가 팩의 대상 밴드 범위를 커버 /
  참조된 renderer·error_rule 타입이 엔진 레지스트리에 존재.

### 2.2 지식 상태 저장소 (아이별 × 팩별)
```yaml
CheckpointState:
  status: unverified | weak_pass | strong_pass | misconception
  taught_expression: string|null   # 아이가 가르친 원문 (칠판 표기)
  false_knowledge: string|null     # 장난 A 오지식 — 그대로 저장
  reask_history: [...]
```
- 모르미의 "배움"의 실체. 발화 생성기는 이 저장소에 있는 것만 안다.
- weak_pass 목록 = '되갚음의 계절' 재질문 큐.

### 2.3 시나리오 플래너 (결정론 — 엔진의 심장)
- 입력: ChildProfile(3축) + 팩의 체크포인트 그래프 + 지식 상태 + 세션 원장.
- 출력: TurnPlan (이번 턴에 모르미가 할 일의 완전한 명세)
```yaml
TurnPlan:
  act: wrong_attempt | reask | echo_learn | apply_contradiction
       | co_explore | disguised_hint | recitation | observe
  checkpoint_id: string
  misconception_id: string|null
  ladder_level: int            # 아이 프로파일에서
  reask_type: counterexample | prerequisite | analogous | null
  content_refs:                # 팩에서 가져올 조각의 주소만
    utterance_template: string
    ladder_material: string
    visualization: {renderer: string, params: {...}}
  constraints:
    echo_phrase: string|null   # 아이 직전 발화에서 추출한 반향 원문
    known_concepts: [checkpoint_id]  # 무지의 일관성용
```
- 체크포인트 선택: 오늘 단원(교과서 사진)을 목표점으로, 선수 사슬을 역추적해
  아이의 통과 지점 바로 위에서 고른다. 오답 선택: 프로파일의 error_position 밴드
  내 오개념 중 미소진 항목.
- 오답 발화(wrong_attempt)의 톤 (2026-07-30 확정): 모르미는 답을 **어렴풋이**
  아는 존재다(decisions 정직성). 오답을 확신형으로 단언하지 않는다 —
  "~인 것 같은데", "~맞지?" 수준의 어렴풋한 톤. "나 진짜 자신 있어" 류 금지.
- 되묻기 확률: 오답 판정 90% / 정답 판정 40~50%.
- 되묻기 유형 선택:
  - 정답 판정 → **유사문제형(analogous) 우선.** 응답 성공 시
    weak_pass → strong_pass 승격 경로.
  - 오답 판정 → 오개념이 특정됨 → counterexample (아이 규칙을 극단값에) /
    선수 결손 의심 → prerequisite / 그 외 → analogous.
- 되묻기 최대 2회. 미해결 시 3단 안전장치로 이관:
  **공동 탐구(co_explore) → 위장 힌트(disguised_hint) → [금지: 모르미가 정답 공개].**
- false_knowledge 보유 체크포인트가 소재로 재등장하면 apply_contradiction 발동
  (팩의 applied_contradiction 장면 사용, 비난 없이 수정 기회 반환).

### 2.4 발화 생성기 (LLM — 표현 전담)
- 프롬프트 조립 슬롯 (출처를 섞지 않는다):
```
[엔진 고정] 페르소나 코어: 서툰 AI 로봇 동생, 반말, 정직 스크립트
[엔진 고정] 하드 제약: 반향 원문 1회 포함 / known_concepts 밖 지식 사용 금지 /
            평가어·죄책감어 금지 / 어휘 수준 ≤ 프로파일
[플래너]   TurnPlan (act, 되묻기 유형 등)
[팩]       utterance_template, 비유 어휘(analogies), ladder_material
[상태]     echo_phrase, taught_expression, 호칭
```
- 출력 검증(코드): echo_phrase 부분열 포함 여부 / 팩 vocabulary 외 교과 어휘
  등장 여부 / 금지어. 실패 시 1회 재생성, 재실패 시 템플릿 원문 폴백.

### 2.5 판정기 (LLM 저지 — 관대 비대칭)
- 입력: 아이 발화 + 현재 체크포인트의 pass_expressions + 오개념 목록.
- 출력: {verdict: pass|fail|unclear, matched: id|null, misconception_detected: id|null}
- **비대칭 규칙**: unclear는 pass로 처리한다. 못 알아들었다고 판정하는 비용이
  배웠다고 판정하는 비용보다 훨씬 크다. (판정 전 장난 분류기 통과 필수)

### 2.6 장난 분류기
- 기준: 발화가 가르침의 형식을 갖췄는가 (내용의 정오 무관).
- A(틀린 가르침) → 판정기 우회, false_knowledge로 저장, 그대로 배움.
- B(형식 없음) → 무반응 + 궤도 복귀. 3연속 시 소프트 종료.
- C(위기 신호) → 전 플로우 이탈, 어른 연계.

### 2.7 렌더러 프리미티브 (결정론 SVG — 생성 AI 금지)
엔진이 제공하는 범용 그리기 함수. 팩은 이름과 파라미터로만 참조한다.
```
circle_partition(n, highlight)   # n등분 원, 일부 강조
bar_partition(n, highlight)      # 띠 모델
number_line(range, marks)        # 수직선
discrete_set(count, group_size)  # 낱개 묶음
place_value_blocks(value)        # 자릿값 블록 (받아올림용 — 이미 범용)
choice_cards(a, b)               # 사다리 0단계 카드
sequence_cards(steps)            # 사다리 4단계 순서 카드
```
- 신규 단원이 새 프리미티브를 요구하면 엔진에 **범용 함수로** 추가한다.
  (예: "피자 그리기"가 아니라 circle_partition)

### 2.8 캘리브레이션 컨트롤러 & 아이 프로파일

```yaml
ChildProfile:
  child_id: string
  nickname_for_mormi: string    # 형아/누나야/선생님 — 첫 만남에 아이가 선택

  # ── 축 1: 오답 위치 ──
  error_position: enum
    - half_step_below   # 하위: 통과 지점 반 걸음 아래
    - just_below        # 중위: 바로 아래 (기본값)
    - at_boundary       # 상위: 통과 경계선 위 (방금 배운 것, 흔들리는 것)

  # ── 축 2: 사다리 단계 ──
  ladder_level: int     # -1(관찰) 0(고르기) 1(한 단어) 2(빈칸) 3(문장 고치기)
                        # 4(순서 설명) 5(역질문, 상위 확장 — 발화 설계 미결)
  # 아이에게 절대 표시하지 않는다.

  # ── 축 3: 세션 템포 ──
  cycles_per_session: int       # 하위 2 / 중위 3 / 상위 3~4
  wait_seconds: int             # 하위 7~10 / 상위 2~3
  # 세션 상한 15분은 프로파일 무관 불변.

  # ── 성공률 밴드 ──
  target_success_band: [float, float]
    # 하위 [0.80, 0.90] / 중위 [0.70, 0.80] / 상위 [0.60, 0.75]

  # ── 신호 이력 ──
  signals:
    recent_success_rate: float
    response_latency_avg: float
    utterance_length_avg: float
    spontaneous_explanation: bool   # 안 물었는데 이유를 말함 = 강한 상향 신호
    silence_dropout_rate: float     # 가드레일 지표
  checkpoint_states: {checkpoint_id: CheckpointState}
```

**초기 배치 (콜드 스타트) — 은닉 배치.** 진단 테스트 없음. 첫 세션이 은닉 배치고사.
1. 전원 동일 시작: ladder 0 + 최하 난도 오개념 (온보딩 시퀀스).
2. 매 응답마다 신호 수집 (latency, 발화 길이, 자발적 설명, 어휘).
3. **비대칭 조정 (하드 규칙)**: 상향은 세션 내 즉시·공격적으로 (상위 아이는
   1세션 내 0→3단계 도달 가능해야 함). 하향은 세션 사이에만·은밀하게 —
   세션 중 하향이 보이면 "내가 못해서 쉬워졌다"가 된다.
4. 목표: 3세션 내 3축 안정 배치.

**이탈 신호 이중 해석 (분기 필수)** — 같은 신호가 구간별로 반대 의미:
```
if recent_success_rate 높음(밴드 상단 초과) and 이탈 신호:
    → 지루함. 오답 위치 상향 + 템포 상승.
elif recent_success_rate 낮음(밴드 하단 미달) and 이탈 신호:
    → 어려움. 사다리 한 칸 하강 (다음 세션부터).
```
이 분기가 없으면 지루한 상위 아이에게 더 쉬운 것을 줘서 이탈을 가속한다.

### 2.9 가드레일 검증기 (모든 출력의 마지막 관문)
- decisions.md 금지 목록 전체: 평가어 칭찬 / 죄책감·손실 표현 / 점수·레벨 어휘 /
  미학습 개념 누출 / 정답 직접 공개(act가 recitation이 아닌데 정답 단언 포함).

### 2.10 리포트 생성기
- 결손 신호 = "규칙형 통과 + 전이형 실패" 조합만으로 산출(결정론).
- 아이 육성 인용은 taught_expression 원문 사용.
- 세 줄 형식:
```
헤드라인: "오늘 ○○이는 N분 동안 선생님이었습니다."
① 이해 완료: [strong_pass 체크포인트] / 결손 신호: [규칙형 통과+전이형 실패 항목]
② 내일 해볼 것: [결손 신호 기반 구체 행동 1개]
③ 아이 육성 인용 + 설명 발화 시간 (전주 대비)
```
- 아이에게 리포트를 '발표회·시험 결과'로 예고하는 보상 경로 사용 금지.
- 보호자 가이드에 추궁 금지 문구 명시.

## 3. 세션 상태 머신 (엔진 고정, 팩 무관)

```
[-1 관찰] ⇄ [① 안부+기억의 증거] → [② 요청+방식 선택]
              → [③ 마이크로 사이클 ×N] → [④ 닫기: 올바른 복창(팩 제공 스크립트)]
어디서든: 아이 종료 선택 → ④ / 장난 B 3연속 → 소프트 종료 / C → 어른 연계
```
- ③ 마이크로 사이클의 내부 순서:
  모르미 시도 → 캘리브레이션 오답 → 아이 가르침 → 판정 → (되묻기 0~2회)
  → 반향 + 칠판 기록. 사이클 수는 프로파일의 cycles_per_session.
- 아이의 종료는 죄책감 없이 수용한다 (④로 점프).
- 데모의 '시나리오 고정 모드' = 이 머신의 전이 조건을 고정한 것. 별도 데모
  코드를 만들지 않는다 (윤리 정당성: 데모와 실물이 같은 기계).

## 4. 팩 컴파일러 (빌드 타임 — LLM 자유 구간)

- 입력: 교과서 텍스트, 성취기준(NCIC), 오개념 문헌.
- LLM이 체크포인트 분해·오개념·프로브·사다리 교보재 초안 생성 →
  **교사/특수교사 검수 게이트**(2주차 자문 인터뷰가 이 게이트) → 팩 확정.
- "지식만 넣으면 알아서 돌아간다"는 경험은 여기서 실현된다. 런타임은 엄밀함 유지.
- 파일럿 로그(오개념 적중률, 되묻기 성공률)가 팩 개정의 입력이 된다(플라이휠).

## 5. 엔진이 팩에게 요구하는 것 / 금지하는 것

| 요구 (팩 린트가 강제) | 금지 |
|---|---|
| 체크포인트 그래프 + 선수 사슬 | 실행 로직, 조건문 |
| 오개념마다 error_rule(등록 타입 참조) | 엔진 미등록 렌더러/규칙 참조 |
| 오개념마다 probes 3종 실발화 | 평가어·죄책감어가 포함된 발화 템플릿 |
| pass_expressions ≥3 | 아동 식별 정보 |
| 사다리 단계별 ladder_materials | |
| 체크포인트별 closing_recitation | |
| applied_contradiction 장면 (장난 A용) | |
| vocabulary (엔진 린트의 금지어 사전이 됨) | |

팩 스키마의 필드 상세 **정본 예시는 `packs/frac-compare.yaml`** 이다.
(구 design-spec §1의 초기 체크포인트 스키마는 이 표와 정본 예시로 대체됨.
통과 상태 4값·CheckpointState는 → 2.2)

## 6. 세션 화면(UI) 사양

- 좌: 모르미 + 말풍선. 말풍선은 **항상 최신 1개** — 과거 발화는 사라지고
  '다시 듣기' 버튼만 남는다.
- 우: 칠판(모르미의 노트) — **화면에 누적되는 유일한 영역.** 쌓이는 것은
  아이의 답이 아니라 모르미가 배운 것(아이 표현 원문 + 출처 스탬프).
- 하: 아이 입력 — 터치 선택지 + 마이크 **병렬** 제공("말해도 되고 눌러도 돼").
- 상: 세션 길이 표시는 시간이 아니라 **개념 사이클 점(●●○)**. 타이머 금지.
- 아이 화면 금지 항목 전체 → decisions.md "아이 화면 금지 목록" (하드 제약).

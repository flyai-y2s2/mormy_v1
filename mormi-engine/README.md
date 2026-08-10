# mormi-engine — v2 오케스트레이터의 LangGraph(Python) 이식

## 아키텍처
```
mormi-web (v2 그대로 유지)              mormi-engine (이 저장소)
  components/* ← 디자인 전부 재사용        FastAPI + LangGraph
  app/api/session/route.ts               POST /session/start, /session/turn
    → 이 서버로 프록시로 축소              같은 TurnResult JSON 반환
  content/fractions.json ←──공유──→ content/ (복사본, 수정 시 동기화)
```

## 그래프 토폴로지 = 설계 원칙
- LLM 노드는 정확히 2개: `classify`(판정, Haiku), `speak`(발화, Sonnet)
- 핸들러 노드 10개는 전부 결정형 — `speak_instruction`(지시문)만 만들고 발화 안 함
- TS에서는 speak가 핸들러 안에 섞여 있었는데, 여기선 그래프 그림에서
  "판단은 코드, 발화는 LLM"이 그대로 보인다

## 이식 상태
| 구성요소 | 상태 |
|---|---|
| SessionState/TurnResult 계약 | 완료 (필드명 TS와 동일) |
| gate/분기 (closing·homework·generalize ack·거부) | 완료 |
| classify 프롬프트 | 완료 (verbatim) |
| taught (일반화 되물음·별노트 게이트·귀속) | 완료 |
| partial (사다리 하강, 2회 통과) | 완료 (요지) |
| off_topic (3회 소프트 종료) | 완료 (요지) |
| dont_know (3단 안전장치 진입) | 완료 (요지) |
| generalize_reask (맞장구/거부 1회 재청) | 완료 (2회 거부 시 speak 음소거 동작) |
| 아이템 전진 (continue → 다음 아이템, 소진 시 finish) | 완료 (신규 continue_next — 숙제 이식 시 여기서 homework 분기) |
| finish (빈 recap 무도장 닫기·done 재진입 무도장) | 완료 (복창 STUB 요지 유지) |
| 콘텐츠 variants (세션마다 다른 분수) | 완료 (unit-4su01-11.json) |
| **wrong / misconception_agree** | **STUB — TS 해당 함수 보고 이식** |
| **homework_answer / onboarding** | **STUB — TS L1269·onboard 이식** |
| 리포터 (세션 후 배치) | 미착수 |

## 패리티 검증 (= "완벽 재현"의 정의)
LLM 발화는 비결정이므로 문자열 비교하지 않는다. 분류 라벨을 목으로 고정하고
**결정형 전이 결과**(phase, ladder, starNotes, report, input)를 비교한다.
```bash
ANTHROPIC_API_KEY=test python3 -m pytest tests/ -q   # 4 passed
```
남은 STUB 이식 시: 같은 시나리오를 TS에 흘려 상태 스냅샷 JSON을 뽑고
tests/에 추가 → 두 구현이 같은 전이를 하는지 기계로 확인.

## 실행
```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...
uvicorn mormi_engine.api:app --port 8000
```
`http://localhost:8000` 을 열면 개발용 테스트 클라이언트(`test_client.html`)가 뜬다.
API 키 없이 배선만 볼 때는 `MORMI_MOCK=1` (분류·발화를 결정형 목으로 대체).

## mormi-web(v2) 통합 — 디자인은 TS, 두뇌는 엔진
v2 는 그대로 두고 **가르치기 턴(판정·전이·발화)만** 이 엔진에 위임한다.
1. 엔진 `.env` 에 `MORMI_CONTENT=fractions.json` (v2 콘텐츠와 아이템 일치 필수)
2. 엔진 실행: `run_server.bat` (포트 8000)
3. mormi-web `.env.local` 에 `MORMI_ENGINE_URL=http://localhost:8000` 추가
4. mormi-web 의 `app/api/session/route.ts` 를 패치 버전으로 교체 → `npm run dev`

`turn` 액션만 `POST /engine/turn` 으로 프록시된다 (상태 왕복 + SSE 토큰 스트리밍).
온보딩·단원선택·사전·계속/마무리 등 나머지 씬·디자인은 전부 TS 가 그대로 담당.
주의: 숙제 검사(homework)·5분 초과 이월(carryOver)은 엔진 미이식 — 통합 모드에선 아직 발동하지 않는다.
콘텐츠는 기본으로 `content/unit-4su01-11.json`(curriculum 추출본 기반 저작)을 로드한다.
`MORMI_CONTENT=fractions.json` 으로 이전 유닛으로 되돌릴 수 있다.

## 콘텐츠 variants (세션마다 다른 숫자)
아이템에 `"variants": [{...}, ...]` 를 두면 세션 시작 시 하나가 무작위로 뽑혀
모든 문자열의 `{key}` 를 치환한다 (문자열 전체가 `"{key}"` 면 숫자 타입 보존 — `visual.compare` 용).
선택 결과는 세션 상태 `variantByItem` 에 고정되어 세션 내내 같은 숫자를 유지한다.
커리큘럼 JSON을 유닛으로 변환할 때도 이 구조를 쓰면 된다. 조사 주의: 단위분수 `1/n` 은
항상 '일'로 끝나 조사가 고정되지만, `{p}/{d}` 꼴은 분자 읽기에 따라 조사가 달라지므로
숫자 바로 뒤 조사를 피해서(쉼표, '쪽' 등) 문장을 짜야 한다.
프론트: route.ts에서 http://localhost:8000/session/* 로 프록시.

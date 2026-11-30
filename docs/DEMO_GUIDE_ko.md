# 데모 준비 (팀 내부용)

수업 자료 "Compiler Project — Demo Checklist" 기준. 데모는 Zoom, 10분, **두 사람 모두 말해야 함**.

## 전날 할 일

- [ ] GitHub 마지막 push는 **12월 6일**
- [ ] 각자 컴퓨터에서 `python -m pytest -q` → 148 passed
- [ ] Git Bash에서 `./run.sh --phase ir tests/cases/ir_easy.usda` 실행 확인 (Windows는 Git Bash 필수)
- [ ] `docs/AI_USAGE.md`의 ✏️ 부분을 각자 채우기
- [ ] 데모 시작 전에 열어 둘 것: 터미널(Git Bash, 프로젝트 폴더), GitHub 저장소, `docs` 폴더
- [ ] 코드 설명은 **GitHub 화면에서** 한다

## 10분 순서

| 시간 | 할 일 | 명령 / 파일 | 말할 것 |
|---|---|---|---|
| 0–1 | 언어 소개 | README의 예제 | "데이터센터 구성을 적는 언어. 랙 전력 같은 값을 순수 함수로 계산하고 규칙 위반을 찾는다" |
| 1–2 | lexer | `./run.sh --phase lex tests/cases/lex_medium.usda` | 토큰마다 줄:칸, 종류, 원래 글자. `check:power`가 토큰 하나인 이유 |
| 2–4 | parser | `./run.sh --phase parse tests/cases/parse_medium.usda` | 연산자가 없는 언어라 중첩을 보여 줌: DC > Room1 > A1 > com5 > Chassis, `fits(sum(...))` 함수 안의 함수 |
| 4–6 | 오류 3개 | 먼저 `docs/errors.md` 화면 → `lex_error`, `parse_error`, `sema_error` | 한 줄 형식 `file:line:col: error[CODE]: message`, 종료 코드 `echo $?` → 2 |
| 6–8 | IR | `./run.sh --phase ir tests/cases/ir_medium.usda --explain` | 한 줄 설명: `ATTR /A1.used double 400 # folded: sum(children.draw)` → 트리에는 식, IR에는 계산된 값 |
| 8–9 | 교수님 테스트 | `./run.sh --phase ... 교수님파일` | 당황하지 말고 그대로 실행 |
| 9–10 | 질문 | | 각자 따로 대답 |

남는 시간이 있으면 백엔드(가산점): `./run.sh --phase usda examples/datacenter/dc.usda`,
`./run.sh --phase plan examples/datacenter/dc.usda examples/datacenter/whatif.usda`

**시작할 때 먼저 말할 것 (감점 줄이기):** "composition은 교수님이 선택이라고 하셔서 main에서는 뺐고, 쓰면 P005 오류가 납니다. composition 버전은 별도 브랜치에 있습니다."

## IR에서 "트리가 못 하는 일" 답변

1. **상수 접기:** 트리의 `sum(children.draw)`가 IR에서는 `400`. 함수가 모두 순수 함수라 컴파일 시점에 계산해도 결과가 같다.
2. **죽은 레코드 제거:** xformOpOrder에 없는 변환(USD가 적용하지 않음), 기본값과 같은 값, 빈 over를 지운다.
3. **평탄화:** 트리는 중첩, IR은 전체 경로가 붙은 한 줄짜리 레코드 목록.

## 예상 질문과 답

| 질문 | 답의 핵심 | 보여 줄 곳 |
|---|---|---|
| 이름이 선언됐는지 검사하는 파일은? | `semantic.py`의 `SymbolTable`. 모든 prim·속성을 전체 경로로 등록. rel 대상은 전부 등록한 뒤 두 번째로 확인(뒤쪽 prim을 가리킬 수 있으니까) | `check_layer()`, `check_prim()` |
| 키워드를 하나 추가하려면? | ① `lexer.py`의 `KEYWORDS`에 추가 → ② `parser.py`의 `parse_item()`에 분기 추가 → ③ 필요하면 `ast_nodes.py`에 노드 → ④ `semantic.py`에 검사 → ⑤ `docs/grammar.md`, 테스트 | |
| AI가 틀린 곳은? | `AI_USAGE.md` 3번: 잘못된 파일에서 traceback, lexer의 `"" in "eE"` 버그 + 본인이 찾은 사례 | `lexer.py` read_number 주석 |
| 오류가 나도 왜 멈추지 않나? | 오류를 `Diagnostics` 바구니에 모으고, 단계가 끝날 때 오류가 있으면 다음 단계로 안 감. 한 번에 여러 오류를 보여 주되 엉뚱한 연쇄 오류는 막음 | `compiler.py`의 `_run()` |
| 빈 파일, 이상한 파일을 주면? | `F001`(없음), `F002`(텍스트 아님), `P003`(빈 프로그램), 종료 코드 2. traceback 없음 | `read_source()` |
| 재귀 하강 파서란? | 문법 규칙 하나 = 함수 하나. prim 안의 prim은 `parse_prim()`이 자기를 다시 부름 | `parse_item()` |
| 함수형 특징은? | 값을 함수 조합으로 정의, 대입·반복·변경 없음, 같은 입력이면 같은 결과 → 그래서 상수 접기가 안전 | `evaluate.py` |

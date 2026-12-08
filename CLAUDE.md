# CLAUDE.md

이 파일은 이 저장소에서 Claude가 작업할 때 알아야 할 맥락을 정리한 것이다.

## 작업 환경

- 2026-11-26 ~ 12-02 오전: claude.ai 웹에서 작업. 2026-12-02부터 **VS Code의 Claude Code로 로컬 클론에서 작업**.
  웹 작업 공간에만 있던 파일(교본 PDF 생성 스크립트, 커밋 안 한 `examples/valid/`)은 없다.
- **로컬 환경**: Windows 11, 한국어 로케일(cp949).
  - `python`은 Microsoft Store 자리표시자라 실행되지 않는다. **`py`**(Python 3.14)를 쓴다: `py -m pytest -q`.
    Git Bash의 `./run.sh`는 알아서 `py`를 찾는다.
  - **사용자는 VS Code의 Git Bash 터미널에서 `./run.sh`를 실행한다**(데모도 같은 방식). PowerShell에서 `.\run.sh`를 치면
    `.sh` 연결 때문에 Git Bash 새 창이 떴다 바로 닫혀 출력이 안 보인다. PowerShell 안내는 필요 없다고 사용자가 말했다.
  - pytest, ruff 설치됨. 컴파일러는 표준 라이브러리만 쓴다(2026-12-08부터 Lark 없음).
  - 파일을 읽고 쓸 때는 항상 `encoding="utf-8"`을 지정한다(경로에 한글 `문서`가 있다).
  - Bash 도구에서 heredoc으로 Python 코드를 넘길 때 `"\n"` 같은 이스케이프가 깨진 적이 있다. 짧은 수정은 Edit 도구로.
- 사용자와는 **한국어**로 대화한다.

## 프로젝트

**Plenum**: OpenUSD 텍스트 형식(`.usda`)을 바탕으로 한 **데이터센터 전용** 구성 언어(HCL에서 영감).
EC3204 컴파일러 수업 프로젝트. 요구사항은 저장소 루트의 `Compiler Project — Demo Checklist.pdf`
(데모 Zoom 10분, **마지막 push 12월 9일 오후 2시** (12월 6일에서 연기됨, 2026-12-07 사용자 알림), 두 사람 모두 발표).

**목표는 IR 생성까지.** 파일 하나를 받아 `lexer → parser → semantic → IR` 4단계.
composition(여러 파일 합치기), 함수 값 계산, 최적화, 백엔드는 범위 밖.
데이터센터 규칙은 함수 계산 없이 할 수 있는 정적 검사만 한다(SEM5xx, 2026-12-08 추가).

## 브랜치

- **`main`: 작업 브랜치이자 제출 브랜치.** 2026-12-08 사용자 결정으로 `ir-only`를 `main`으로 옮겼다
  (`main`을 `ir-only`의 `5379d89`로 강제 푸시, 원격 `ir-only` 삭제). 옛 `main`은 `8e7e65b`였고, 그 커밋은 `simple`에도 있다.
- `simple`, `feature/composition`(첫 커밋)은 지금 방향과 다르다. 참고만 한다.
- 아래 표는 2026-12-03 비교다. 열 이름의 `main`은 **옛 main**(`8e7e65b`), `ir-only`는 **지금 main**이다.

| | `main` | `simple` | `ir-only` |
|---|---|---|---|
| 규모 | 약 2,600줄, 9단계, 테스트 148 | 약 1,500줄, 테스트 141 (`9d6d973`) | 약 1,400줄, 4단계, 테스트 134 (12-03 기준, 12-08 지금 167) |
| lexer, parser | 손으로 짬 (글자 단위, 재귀 하강), 의존성 없음 | main과 같음 | 손으로 짬 (2026-12-08, 전에는 Lark) + `ast_builder.py` |
| prim 타입 | 범용 USD: Xform/Scope/Mesh/Cube/Sphere | main과 같음 | 데이터센터 6개, `SCHEMA`·`PARENTS` |
| 값 타입 | int float double string token bool asset, 벡터, 배열, 튜플, uniform, listop | main과 같음 | int double string bool rel |
| 랙·서버 구분 | 가진 속성으로 (`totalU`, `slot`) | main과 같음 | prim 타입으로 |
| composition 문법 | P005 오류 | main과 같음 | 받아들임, 못 찾은 이름은 `external` |
| 함수 계산 | 함 (E401 순환, E404 단위, `usage()` 스냅샷) | 함 (E404 단위 검사 없음, `usage`는 인자 3개만) | 안 함 (타입만) |
| 데이터센터 규칙 | E301–E307, 원인 추적 줄 | E301–E307, 한 줄 메시지 | 12-03엔 없음, 12-08에 정적 규칙 SEM501–503 |
| IR | 평평한 PRIM/ATTR 레코드 + 상수 접기 + 죽은 레코드 제거 | main과 같음 (`ir.py` 하나) | annotated AST |
| 부가 기능 | 백엔드 usda/obj, report, plan, `--explain`, `-O0` | 없음 | 없음 |
| 오류 코드 | F/L/P/E + 경고 W202 | main과 같음 (E404 없음) | FIL/LEX/SYN/SEM, 경고 없음 |
| 문서 | `docs/DEMO_GUIDE_ko.md` 있음 | main과 같음 | 이 CLAUDE.md, 교본 PDF |

- 옛 `main`과 `simple`에 같이 있는 문서 문제: `docs/errors.md`가 없는 파일 `tests/test_errors_doc.py`를 언급한다
  (실제 검사는 `tests/test_cli.py`). `semantic.py` 주석에 옛 명령 `emit symbols`가 남아 있다.
- 이 CLAUDE.md는 지금 `main`에만 있다. `simple`로 checkout하면 보이지 않는다.

## 실행

```bash
./run.sh --phase lex|parse|sema|ir FILE     # PDF가 정한 명령. 0 = 정상, 2 = 잘못된 프로그램, 1 = 컴파일러 버그
py -m pytest -q                             # 167개
py -m ruff check plenum tests
py tests/test_cli.py --update               # tests/cases/expected/*.out 다시 만들기 (출력을 일부러 바꿨을 때만)
```

각 단계 출력: lex = `줄:열 종류 원래글자`, parse = 파스 트리(규칙 이름, Lark 시절과 같은 모양), sema = 심볼 테이블, ir = annotated AST.
오류가 있으면 결과는 출력하지 않고 stderr에 `file:line:col: error[CODE]: message`만 쓴다.
단계 하나에서 오류가 나면 그 단계에서 멈춘다(연쇄 오류 방지).

## 코드 구조 (`plenum/`)

| 파일 | 역할 |
|---|---|
| `lexer.py` | 1단계. 글자를 하나씩 읽는 손으로 짠 lexer. 값 변환, LEX001–005 |
| `parser.py` | 2단계. 재귀 하강 파서(규칙 하나 = 함수 하나), 파스 트리 `Tree`. 오류 복구: SYN001 패닉 모드(`items()`가 `ParseError`를 받고 `sync()`), SYN002 가짜 `}`(`unclosed()`) |
| `ast_builder.py` | 2단계. 파스 트리 → AST. 메타데이터 모양 오류는 SYN005 |
| `ast_nodes.py` | AST 노드. `# semantic이 채움` 칸(path, cast, Name.decl/external, Member.owner, Call.type) |
| `semantic.py` | 3단계. 경로 기반 심볼 테이블, 데이터센터 스키마, 부모 타입 규칙, 이름 해석(SEM105), 함수 인자·결과 타입 |
| `rules.py` | 3단계 마지막 패스. 데이터센터 규칙 SEM501(슬롯 겹침), SEM502(랙 높이 초과), SEM503(작업 대상이 서버 아님) |
| `ir.py` | 4단계. annotated AST 출력 |
| `compiler.py` | `run(path, phase)`: 파일 읽기(FIL001/002), 단계 실행, SYN003(빈 프로그램), SYN004(RecursionError) |
| `__main__.py` | `--phase` 명령줄. 예외는 잡아서 종료 코드 1 |

테스트: `tests/test_stages.py`(단위), `tests/test_cli.py`(run.sh 규칙, 기대 출력, 이상한 입력, errors.md 대조).
`tests/cases/`: 단계마다 easy/medium/error 3개 + `expected/`. `tests/errors/<CODE>.usda`: 코드마다 그 오류를 내는 프로그램.
문서: `docs/errors.md`, `docs/grammar.md`, `docs/AI_USAGE.md`(2026-12-08 완성: 팀 요약 1–5, 사람별 기록, Log. 이름은 한글로). 예제: `examples/datacenter/`.

## 설계 결정 (2026-12-02)

- **IR = annotated AST** (사용자 결정. PDF: "Your IR could be annotated AST"). parse 단계는 파스 트리를 보여 주고,
  IR은 semantic이 채운 정보(전체 경로, 이름 → 선언 `/A1.used:double`, `children.draw` → `/A1/*.draw`,
  함수 결과 타입, `int -> double` 변환)를 보여 준다. 예전의 평평한 레코드 IR은 지웠다.
- **데이터센터 전용으로 축소** (사용자 요청: 범용 USD 기능은 하지 않아도 됨).
  - prim 타입: `Datacenter, Room, Rack, Server, Job, Group`. 스키마와 부모 규칙은 `semantic.py`의 `SCHEMA`, `PARENTS`.
  - 값 타입: `int, double, string, bool, rel`. `check:*`는 bool, 어느 prim에나.
  - 뺀 것: Xform/Scope/Mesh/Cube/Sphere, xformOp, visibility 등 기하 스키마, 벡터·배열 타입, 튜플, `uniform`, listop(prepend 등).
  - 남긴 USD 구조 문법: `def/over/class`, `references`, `variants`/`variantSet`, `subLayers`, `defaultPrim`, `customData`.
- **오류 코드에 단계 접두어** (사용자 요청): `FIL`, `LEX`, `SYN`, `SEM`(1xx 이름·prim, 2xx 타입·값, 3xx 함수, 4xx variant).
  경고는 없다(예전 W103 → SEM402 오류).
- 이름 검사: 같은 prim(variant 안이면 variant → prim)에서 찾는다. 속성을 먼저 모두 등록하고 검사하므로 뒤에 선언된 것도 된다.
  `over` prim이나 `references`가 있는 prim에서 못 찾은 이름은 오류 대신 `external`.
- 이름이 중복된 prim(SEM103)은 본문을 검사하지 않는다(SEM104 연쇄 방지).
- **Lark 제거 (2026-12-08, 사용자 결정)**: 설치 없이 돌아가고(체크리스트 6-7, 자동 채점 PC) 한 줄씩 설명하기 쉽게
  lexer와 parser를 손으로 다시 짰다. `grammar.lark`, `grammar.py` 삭제. 문법은 `docs/grammar.md`와 `parser.py` 머리말.
  Lark 버전과 비교: 3,000개 넘는 프로그램(테스트, 예제, 무작위 변형)에서 종료 코드·stdout(lex/parse/sema/ir 출력)·첫 번째 오류가 모두 같다.
  달라진 것: SYN001 메시지 문구 일부(LALR 기대 집합 대신 문맥에 맞는 말), 연쇄 오류가 줄어듦
  (`sync()`가 틀린 줄 안의 `{ }` 짝은 본문 끝으로 보지 않음), 닫히지 않은 5천 단계 중첩에서 Lark 버전은 20초 넘게 걸렸는데 지금은 바로 SYN004.
- 키워드는 lexer가 단어를 읽은 뒤 `KEYWORDS` 표로 바꾼다. 숫자는 `1.2.3`까지 넉넉히 읽고 변환 실패면 LEX005.
- lexer가 멈추지 않게: 닫히지 않은 문자열은 줄 끝까지로 살리고(LEX001), 알 수 없는 문자는 한 글자 버린다(LEX002).
- `x = name (`는 함수 호출로 읽는다(`expr()`).
- **죽은 코드 점검 (2026-12-08)**: 테스트 전체 + 예제 + 범위 밖 입력으로 줄 단위 측정. 실행 안 되는 줄은
  `__main__.py`의 `sys.exit(main())` 하나뿐(subprocess로만 실행되어 측정에 안 잡힘). 안 쓰는 함수·상수·필드·인자 없음.
  `Diagnostics.codes()`(테스트 전용)는 지우고 테스트의 `error_codes()`로 옮겼다. `ASTBuilder` 메서드는 `meta` 인자를 받지 않고,
  위치가 필요한 list·dict만 `self.first`(지금 바꾸는 노드의 첫 토큰)를 쓴다. 파서가 만드는 트리 노드 이름과 `ASTBuilder` 메서드는 1:1.
- **데이터센터 규칙 (2026-12-08, 사용자 결정: 함수 계산은 하지 않고 정적 규칙만)**: `rules.py`, semantic의 마지막 패스.
  다른 SEM 오류가 없을 때만 돈다. 파일에 정수 리터럴로 적힌 값만 보고 모르는 값은 건너뛴다(확실히 틀린 것만 오류).
  모르는 `heightU`는 1로 친다(하한이라 겹침 판정이 안전). variant 안의 값·prim은 보지 않는다.
  랙은 `def Rack`이나 타입 없는 `over`. `totalU`를 모르면 높이 검사(SEM502)만 건너뛴다.
  관계 대상이 존재하는지(simple의 E206)는 **넣지 않았다**: 대상이 다른 파일에 있는 게 정상이다(`jobs.usda` → `ops.usda`).
  SEM503도 대상이 이 파일에 있을 때만. 함수 계산이 필요한 것(simple의 E302 `check:` 거짓, E305 용량, E307 down)은 없음.

## 알려진 이슈 / 미결 사항

- 2026-12-08: `custom rel`을 허용하도록 고쳤다(전에는 `ast_builder.py`가 `rel` 앞의 `custom`을 무시해서 SEM106).
  테스트 `test_custom_relationship_is_allowed` 추가(그때 135개, 이후 SEM501–503, 손 파서 테스트까지 더해 지금 167개), README 한계 항목 삭제, grammar.md·교본에 예제 추가.
- 빈 파일은 `--phase lex`에서는 정상(EOF만), parse부터 SYN003. **그대로 두기로 결정**(2026-12-08 사용자).
  SYN003은 문법(`start: layer_meta? prim*`)이 아니라 `compiler.py`가 파싱 뒤 prim 0개를 검사해서 낸다.
- 2026-12-02 작업은 `466bc5b`로 커밋·푸시했다(origin/ir-only). 2026-12-03 CLAUDE.md 정리도 커밋·푸시했다(`64db94e`).
  브랜치 비교 표를 넣은 수정도 같은 날 커밋·푸시했다.
  커밋·푸시는 사용자가 요청할 때만. 데모 체크리스트 PDF는 수업 자료라 커밋하지 않는다(사용자 결정).
- 남은 일: 데모 리허설. (`docs/AI_USAGE.md`는 2026-12-08에 두 사람 기록을 합쳐 완성했다.)

## 언어 교본 (저장소 밖: `../manual/`)

- `Plenum_언어_교본.pdf`: A4, 50쪽, 한국어, 입문자용. 2026-12-02에 새 언어(데이터센터 전용, SEM 접두어, annotated AST IR) 기준으로 새로 만들었고, 2026-12-08에 `custom rel`과 데이터센터 규칙(SEM501–503)을 반영했다.
- 원본 `manual.md` + `build.py` + `style.css`. `cd ../manual && py build.py`로 다시 만든다.
  ```` ```plenum PHASE EXPECT out ```` 예제와 `@include`(저장소 예제 파일)를 실제 컴파일러로 실행해서
  기대(ok 또는 오류 코드 목록)와 다르면 PDF를 만들지 않는다. 출력 상자는 컴파일러 출력 그대로. 오류 코드 표와 문법 요약은
  `docs/errors.md`, `docs/grammar.md`에서 읽어 온다. 지금 예제 60개 모두 통과.
- 원본은 사용자 로컬 PC의 `../manual/`에만 있다(Lark 제거 커밋을 만든 환경에는 없었다).
  2026-12-08 Lark 제거 뒤 설치 안내와 부록 A의 "원본은 grammar.lark" 문장을 고치고 다시 만들었다(예제 60개 통과).
  새 PDF를 저장소 루트 `Plenum_언어_교본.pdf`에도 복사했다.
- **언어나 출력 형식을 바꾸면 `py build.py`를 다시 돌려서 교본도 맞춘다.** PDF 렌더링은 Chrome 헤드리스, 페이지 확인은 PyMuPDF.

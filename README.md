# Plenum

**An OpenUSD-based Functional Configuration Language for Datacenters, Inspired by HCL**

데이터센터 구성(랙, 서버, 작업 배정)을 miniUSD 파일 하나로 적으면,
함수로 정의된 값(`sum`, `fits` ...)을 계산하고, 데이터센터 규칙 위반을 찾아낸 뒤,
최적화한 레코드 리스트를 두 백엔드(.usda, .obj)로 출력하는 컴파일러.
Python 3.10 이상, 외부 라이브러리 없음 (테스트만 pytest).

> **브랜치 안내**
> - `main` (지금 이 브랜치): composition(subLayers, references, variantSet) **없는** 버전. 파일 하나를 컴파일한다.
> - `feature/composition`: 여러 팀 파일을 합치는 composition까지 **들어간** 버전. 감당할 수 있으면 나중에 합친다.

---

## 0. 수업 요구사항과 구현 위치

### 필수 의미 검사 (01_Introduction 슬라이드 9 노트: "This is where the real grading happens")

| 요구사항 | 코드 | 위치 |
|---|---|---|
| 같은 부모 아래 형제 이름 중복 | E104 (prim), E109 (속성) | `semantic.py` 경로 기반 심볼 테이블 |
| 모르는 prim 타입 | E101 | `semantic.py` |
| 모르는 속성 이름 | E112 (비슷한 이름 제안) | `semantic.py` 스키마 |
| 선언 타입과 리터럴 불일치 (`float3 x = 5`) | E102 | `semantic.py` |
| rel 대상 경로가 존재하지 않음 | E206 | `semantic.py` 심볼 테이블 |
| xformOpOrder가 정의 안 된 op를 가리킴 | E207 | `semantic.py` 심볼 테이블 |
| sum(faceVertexCounts) ≠ len(faceVertexIndices) | E208 | `semantic.py` |
| 인덱스가 points 범위 밖 | E209 | `semantic.py` |
| reference 순환 (A → B → A) | 해당 없음 | 이 버전은 references가 없음 (`feature/composition`에는 E203) |
| 어디에도 없는 경로에 over (경고) | W202 | `semantic.py` |

### 마일스톤 (슬라이드 9 노트의 Suggested milestones)

| 마일스톤 | 구현 | 확인 명령 |
|---|---|---|
| 1. 파일 하나 lexer + parser → AST dump | `lexer.py`, `parser.py` | `emit tokens`, `emit ast` |
| 2. 의미 검사 + 경로 기반 심볼 테이블 | `semantic.py` | `emit symbols` |
| 3. composition과 값 결정, usdcat 비교 | **이 버전에서는 제외** (교수님: 안 해도 됨). 대신 장면 트리 `scene.py` | `emit scene` |
| 4. 레코드 리스트로 평탄화 + 최적화 패스 2개 | `records.py`, `optimize.py` | `emit records` |
| 5. 백엔드 2개 | `backends/usda.py`, `backends/obj.py` | `build -o ... --obj ...` |

### LLM 사용 조건 (슬라이드 10)

| 조건 | 대응 |
|---|---|
| 단계마다 별도 모듈 | 단계 하나 = 파일 하나 (2절) |
| 단계마다 출력 검증, 테스트 장치 | `emit` 명령으로 단계별 출력 확인, `tests/test_stages.py` 57개 |
| 단계적으로 통합, 안정화 후 확장 | `compiler.py`가 단계를 순서대로 연결. composition은 별도 브랜치에서 확장 |
| LLM 사용 기록 | `docs/LLM_USAGE.md` (직접 이어서 기록할 것) |
| 데모 때 질문에 답할 수 있어야 함 | 각 파일 맨 위 설명 + 이 README 4·5절 |

---

## 1. 바로 실행해 보기

프로젝트 루트(이 README가 있는 폴더)에서 실행한다.

```bash
# 정상 구성: .usda + .obj + 보고서 (PASS)
python -m plenum build examples/datacenter/dc.usda -o out.usda --obj out.obj

# what-if: com5를 gpu로 바꾼 파일 → 슬롯 겹침(E301) + 전력 초과(E302)
python -m plenum build examples/datacenter/whatif.usda -o out_whatif.usda --obj out_whatif.obj

# 두 파일을 비교해서 바뀌는 값과 새로 생기는 오류 보기
python -m plenum plan examples/datacenter/dc.usda examples/datacenter/whatif.usda

# 오류 데모: 한 번 실행으로 여러 단계 오류를 모두 보고
python -m plenum build examples/errors/broken.usda -o /dev/null

# 단계별 중간 결과 (발표 시연용)
python -m plenum emit tokens  examples/datacenter/snapshot.usda   # 1 토큰
python -m plenum emit ast     examples/datacenter/snapshot.usda   # 2 AST
python -m plenum emit symbols examples/datacenter/dc.usda         # 3 심볼 테이블
python -m plenum emit scene   examples/datacenter/dc.usda         # 4 장면 트리
python -m plenum emit records examples/datacenter/dc.usda         # 7~8 레코드 + 패스 로그

# 테스트
python -m pytest -q
```

`.obj` 파일은 Blender, Windows 3D 뷰어, 온라인 OBJ 뷰어 등에서 열 수 있다.

---

## 2. 폴더 구조

```
plenum/
  diagnostics.py     오류·경고 모음
  lexer.py           1. 어휘 분석
  ast_nodes.py       2. AST 노드 정의 + 출력
  parser.py          2. 구문 분석 (재귀 하강 + 오류 복구)
  semantic.py        3. 의미 분석 (경로 기반 심볼 테이블, 스키마, 채점 항목 전부)
  scene.py           4. 장면 트리 (경로로 찾을 수 있는 트리)
  evaluate.py        5. 함수 평가 (순수 함수, 의존성 분석, 단위 검사, 스냅샷 읽기)
  validate.py        6. 도메인 검증 (슬롯, 전력, 작업 배정)
  records.py         7. 레코드 리스트로 평탄화
  optimize.py        8. 최적화 패스 2개
  backends/usda.py   9-1. 백엔드: .usda
  backends/obj.py    9-2. 백엔드: .obj (3D 모델)
  report.py          검증 보고서
  compiler.py        파이프라인 드라이버 + plan(what-if 비교)
  __main__.py        명령줄
examples/datacenter/  데모 (dc.usda, whatif.usda, snapshot.usda)
examples/errors/      오류 데모
tests/test_stages.py  단계별 테스트 57개
docs/grammar.md       문법(EBNF), 토큰, 타입, 내장함수
docs/LLM_USAGE.md     LLM 사용 기록
```

**읽는 순서 추천:** `examples/datacenter/dc.usda` → `lexer.py` → `parser.py` → `semantic.py` → `scene.py` → `evaluate.py` → `optimize.py` → `backends/`. 각 파일 맨 위 설명(docstring)에 그 단계의 역할과 핵심 아이디어를 적어 두었다.

---

## 3. 데모 시나리오

| 파일 | 내용 |
|---|---|
| `dc.usda` | 서버실 Room1(Scope), 랙 A1·A2(Xform, 바닥판·윗판 Cube, 전원등 Sphere), 서버 com5~com8, 케이블 트레이(Mesh), 작업 배정(Jobs), 모니터 규칙(Monitors). 결과 PASS |
| `whatif.usda` | dc.usda와 같은데 com5만 gpu 사양(1500 W, 2U)으로 바꾼 파일 |
| `snapshot.usda` | 모니터링 도구가 내보낸 사용량 스냅샷. dc.usda가 `usage()`로 읽는다 |

랙의 전력 합계와 검사는 함수로 적는다.
```
double used = sum(children.draw)          # 자식 서버들의 draw 합
bool check:power = fits(used, powerLimit) # used ≤ powerLimit 인가
```

핵심 장면: com5의 사양을 gpu로 바꾸면 오류 두 개가 생긴다. gpu는 2U라서 com5(U1–2)가 com6(U2–3)과 겹치고, 랙 전력이 1500+1500+400 = 3400 W로 한도 3000 W를 넘는다. `.obj`를 3D 뷰어로 열면 겹친 서버가 실제로 보인다.

```
error E302: check 'power' failed at </DC/Room1/A1>: fits(used, powerLimit)
    used = sum(children.draw) = 3400 W  ← whatif.usda:22:13
        com5     1500 W     ← whatif.usda:57:17
        com6     1500 W     ← whatif.usda:75:17
        com7     400 W      ← whatif.usda:93:17
    powerLimit = 3000 W  ← whatif.usda:19:13
```

---

## 4. 단계별 설명 (발표 때 이대로 설명하면 된다)

### 1. Lexer (`lexer.py`)
문자를 하나씩 읽어 토큰으로 자른다. 토큰마다 줄·열을 기억해서 모든 오류 메시지가 위치를 가리킨다.
`@...@`는 ASSET(파일 경로), `<...>`는 PATH(prim 경로), `check:power`처럼 콜론으로 이어진 이름은 IDENT 하나.
오류 복구: 닫히지 않은 문자열(L001)은 줄 끝에서 끝난 것으로 보고 토큰을 만든다. 토큰을 버리면 파서가 엉뚱한 오류를 연달아 내기 때문.

### 2. Parser (`parser.py`)
재귀 하강 파서: `docs/grammar.md`의 규칙 하나가 메서드 하나. 결과 AST는 언어 구조 기준(Layer, PrimSpec, Property, Expr)이다.
오류 복구: 패닉 모드(다음 줄의 문장 시작까지 건너뜀) + 구 단위 복구(파일 끝까지 `}`가 없으면 있었던 것처럼 처리).
composition 문법(`references`, `variantSet` 등)은 E120으로 알려 주고 건너뛴다.

### 3. Semantic (`semantic.py`)
**경로 기반 심볼 테이블:** 모든 prim·속성을 전체 경로(`/DC/Room1/A1.totalU`)로 등록한다. 쓰임새 세 가지: 같은 경로가 두 번이면 중복(E104, E109), rel 대상이 테이블에 있는지(E206), xformOpOrder의 op가 그 prim에 있는지(E207).
rel은 파일 뒤쪽 prim을 가리킬 수 있으므로, 전체를 다 등록한 뒤 두 번째로 확인한다.
**스키마:** prim 타입별로 쓸 수 있는 속성 이름과 타입(Cube.size는 double, Scope는 변환 없음 등) + 데이터센터 속성(slot, draw ...). 스키마에 없는 이름은 `custom` 키워드로 사용자 정의임을 밝혀야 하고, 아니면 E112(비슷한 이름 제안).

### 4. Scene (`scene.py`)
AST를 경로로 바로 찾을 수 있는 트리(dict)로 바꾼다. 속성마다 값과 출처(파일:줄)를 함께 들고 다녀서, 이후 오류 메시지가 원인 위치를 짚을 수 있다.

### 5. Evaluation (`evaluate.py`)
`sum(children.draw)` 같은 함수 호출을 값으로 계산한다. 장면 트리가 다 만들어진 뒤여야 자식들을 볼 수 있다.
의존성 분석(깊이 우선, 계산 중인 값을 다시 만나면 E401 순환), 메모이제이션(값은 한 번 정해지면 안 바뀜), 단위 검사(E404).
`usage(@./snapshot.usda@, </Metrics/com6>, "cpuUsage")`는 스냅샷 파일을 읽어서 값을 가져온다.

### 6. Validation (`validate.py`)
가진 속성으로 역할을 판단한다(`totalU`면 랙, `slot`이면 장비, `target`+`reqCores`면 작업).
슬롯 겹침(E301), check 실패(E302), 랙 높이 초과(E303), 작업 과부하(E305), 서버가 아닌 대상(E306), 다운된 서버(E307). 오류마다 값이 적힌 파일·줄을 함께 보여준다.

### 7. 레코드 리스트 (`records.py`)
트리를 깊이 우선 순서의 평평한 목록으로 바꾼다. 최적화 패스가 "이 줄을 지워도 되나"를 한 줄씩 판단하기 쉽다. C 컴파일러의 IR(3-주소 코드)과 같은 역할.

### 8. 최적화 패스 2개 (`optimize.py`)
- **패스 1. 상수 접기 (constant folding):** `sum(children.draw)` → `2300`. 모든 내장함수가 순수 함수라서 컴파일 시점에 계산해도 결과가 같다.
- **패스 2. 죽은 레코드 제거 (dead code elimination):** 결과에 영향 없는 레코드 삭제. xformOpOrder에 없는 xformOp(USD가 적용하지 않음 = dead store), 기본값과 같은 속성(`visibility = "inherited"`), 값 없는 선언, 빈 over prim.
- `-O0`은 패스 1만, `-O1`(기본)은 둘 다. `emit records`로 패스마다 무엇이 바뀌었는지 로그를 볼 수 있다.

### 9. 백엔드 2개 (`backends/`)
같은 레코드 리스트를 받아 다른 출력을 만든다 (C 컴파일러의 x86 / ARM 백엔드와 같은 구조).
- **usda:** 함수가 모두 값으로 바뀐 순수 miniUSD. 실제 USD 도구로도 열린다.
- **obj:** 3D 모델. Cube·Sphere·Mesh를 다면체로 만들고, xformOpOrder 순서로 translate·scale을 합성해 월드 좌표를 계산한다. invisible은 자식까지 숨긴다. Plenum 규칙: `slot` 속성은 (slot−1)×0.1만큼 위로 올려 랙에 쌓인 모습이 된다.

---

## 5. 설계 결정 (질문받기 좋은 부분)

**함수형 특징은 어디에?** 값을 숫자 대신 함수 조합으로 정의한다(`fits(used, powerLimit)`, `used = sum(children.draw)`). 대입·반복문·값 변경이 없고, 같은 입력 파일이면 항상 같은 결과. 그래서 상수 접기 최적화가 안전하다. 스냅샷이 바뀌면 데이터를 고치는 게 아니라 새 입력으로 다시 컴파일한다.

**확장 문법은 최소한으로.** USD에 없는 것은 "함수 호출식" 하나뿐. 검사 규칙은 USD식 이름공간 속성 `bool check:power`, 단위는 USD 표준 메타데이터 `customData = {string unit = "W"}`로 표현했다. 백엔드 출력은 순수 miniUSD.

**composition을 뺀 이유.** 교수님이 슬라이드의 composition 부분은 안 해도 된다고 하셨다. 대신 스냅샷은 `usage()` 함수가 파일을 직접 읽는 방식으로 바꿨다(팀원의 원래 아이디어인 "함수로 자원 데이터를 받아온다"에 더 가깝다). what-if는 파일 두 개를 `plan`으로 비교한다. composition 버전은 `feature/composition` 브랜치에 보관.

**검사를 의미 분석에 모은 이유.** 파일이 하나뿐이라, rel 대상·xformOpOrder·Mesh 검사도 심볼 테이블만으로 판단할 수 있다.

---

## 6. 오류 코드

| 단계 | 코드 | 의미 |
|---|---|---|
| Lexer | L001–L005 | 닫히지 않은 문자열 / 알 수 없는 문자 / 닫히지 않은 경로 `<` / 닫히지 않은 asset `@` / 잘못된 숫자 |
| Parser | P001 / P002 | 문법 오류 / 파일 끝까지 `}` 없음 |
| | E120 | composition 문법 사용 (이 버전은 미지원) |
| Semantic | E101 | 5가지 외의 prim 타입 |
| | E102 | 타입 불일치 (리터럴, 스키마, 함수 결과) |
| | E104 / E109 | prim 이름 중복 / 속성 이름 중복 |
| | E105 | 도메인 범위 위반 (slot ≥ 1 등) |
| | E106 / E110 | 없는 내장함수 / 인자 수 틀림 |
| | E107 / E108 / E111 | def에 타입 없음 / 없는 속성 타입 / rel 경로가 절대경로 아님 |
| | E112 / E113 | 모르는 속성 이름(custom 아님), Scope에 변환 / 허용되지 않은 값 |
| | E206 / E207 / E208 / E209 | rel 대상 없음 / xformOpOrder의 op 없음 / Mesh 면 개수 불일치 / Mesh 인덱스 범위 밖 |
| | W202 | 어디에도 정의되지 않은 prim에 over |
| Evaluation | E401 / E402 / E403 / E404 / E405 | 순환 계산 / usage 대상 없음 / 없는 속성 참조 / 단위 불일치 / 스냅샷 파일 없음 |
| Validation | E301 / E302 / E303 | 슬롯 겹침 / check 실패 / 랙 높이 초과 |
| | E305 / E306 / E307 | 작업 과부하 / 작업 대상이 서버 아님 / 다운된 서버에 배정 |

---

## 7. 현재 한계와 확장 아이디어

- **composition 없음:** 서버마다 사양을 직접 다 적어야 한다(반복). `feature/composition` 브랜치에서는 서버 클래스를 references로 재사용하고 사양을 variantSet으로 고른다.
- 랙과 Mesh 설비(케이블 트레이)의 공간 간섭 검사는 없다 (바운딩 박스 비교로 추가 가능).
- 회전(rotate)은 .obj 계산에 쓰지 않는다 (이동과 크기만).
- 확장 후보: 공간 간섭 검사, HCL의 `count` 반복 생성 문법, 빈 슬롯 추천.

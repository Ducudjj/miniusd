# Plenum

**An OpenUSD-based Functional Configuration Language for Datacenters, Inspired by HCL**

시설팀·운영팀·작업팀이 각자 쓴 miniUSD 파일을 하나로 합치고(composition),
함수로 정의된 값을 계산하고, 데이터센터 규칙 위반을 찾아낸 뒤,
최적화한 레코드 리스트를 두 백엔드(.usda, .obj)로 출력하는 컴파일러.
Python 3.10 이상, 외부 라이브러리 없음 (테스트만 pytest).

---

## 0. 수업 요구사항과 구현 위치

수업 자료(01_Introduction 슬라이드 9의 노트, 슬라이드 10)의 항목을 어디서 처리하는지 정리했다.

### 필수 의미 검사 ("This is where the real grading happens")

| 요구사항 | 코드 | 위치 |
|---|---|---|
| 같은 부모 아래 형제 이름 중복 | E104 (prim), E109 (속성) | `semantic.py` 경로 기반 심볼 테이블 |
| 모르는 prim 타입 | E101 | `semantic.py` |
| 모르는 속성 이름 | E112 (비슷한 이름 제안) | `semantic.py` 스키마 |
| 선언 타입과 리터럴 불일치 (`float3 x = 5`) | E102 | `semantic.py` |
| rel 대상 경로가 존재하지 않음 | E206 | `stage_checks.py` (합성 후) |
| xformOpOrder가 정의 안 된 op를 가리킴 | E207 | `stage_checks.py` (합성 후) |
| sum(faceVertexCounts) ≠ len(faceVertexIndices) | E208 | `stage_checks.py` |
| 인덱스가 points 범위 밖 | E209 | `stage_checks.py` |
| reference 순환 (A → B → A) | E203 | `compose.py` |
| 어디에도 없는 경로에 over (경고) | W202 | `compose.py` |

### 마일스톤

| 마일스톤 | 구현 | 확인 명령 |
|---|---|---|
| 1. 파일 하나 lexer + parser → AST dump | `lexer.py`, `parser.py` | `emit tokens`, `emit ast` |
| 2. 의미 검사 + 경로 기반 심볼 테이블 | `semantic.py` | `emit symbols` |
| 3. composition과 값 결정 → 합성 트리, usdcat --flatten과 비교 | `compose.py`, `diff.py` | `emit stage`, `diff` |
| 4. 레코드 리스트로 평탄화 + 최적화 패스 2개 | `records.py`, `optimize.py` | `emit records` |
| 5. 백엔드 2개 | `backends/usda.py`, `backends/obj.py` | `build -o ... --obj ...` |

### LLM 사용 조건 (슬라이드 10)

| 조건 | 대응 |
|---|---|
| 단계마다 별도 모듈 | 단계 하나 = 파일 하나 (아래 2절) |
| 단계마다 출력 검증, 테스트 장치 | `emit` 명령으로 단계별 출력 확인, `tests/test_stages.py` 63개 |
| 단계적으로 통합, 안정화 후 확장 | `compiler.py`가 단계를 순서대로 연결 |
| LLM 사용 기록 | `docs/LLM_USAGE.md` (직접 이어서 기록할 것) |
| 데모 때 질문에 답할 수 있어야 함 | 각 파일 맨 위 설명 + 이 README 4·5절 |

---

## 1. 바로 실행해 보기

프로젝트 루트(이 README가 있는 폴더)에서 실행한다.

```bash
# 수업 예제 (geom / scene / overrides): Q1 size=3, Q2 Slot_B invisible, Q3 Body 있음
python -m plenum build examples/slides/scene.usda -O0

# 데이터센터 정상 구성: .usda + .obj + 보고서 (PASS)
python -m plenum build examples/datacenter/dc.usda -o out.usda --obj out.obj

# what-if: com5를 gpu로 → 슬롯 겹침(E301) + 전력 초과(E302)
python -m plenum build examples/datacenter/whatif.usda -o out_whatif.usda --obj out_whatif.obj

# 바뀌는 점과 새로 생기는 오류 미리 보기
python -m plenum plan examples/datacenter/dc.usda examples/datacenter/whatif.usda

# 오류 데모: 한 번 실행으로 여러 단계 오류를 모두 보고
python -m plenum build examples/errors/broken.usda -o /dev/null

# 단계별 중간 결과 (발표 시연용)
python -m plenum emit tokens  examples/datacenter/ops.usda              # 1
python -m plenum emit ast     examples/datacenter/classes/server.usda   # 2
python -m plenum emit symbols examples/datacenter/classes/server.usda   # 3
python -m plenum emit ir      examples/datacenter/classes/server.usda   # 4
python -m plenum emit stage   examples/datacenter/whatif.usda           # 5
python -m plenum emit records examples/slides/scene.usda                # 7.5 + 8

# 테스트
python -m pytest -q
```

### usdcat과 비교하기 (본인 PC에서)

```bash
pip install usd-core
usdcat --flatten examples/slides/scene.usda > expected.usda
python -m plenum build examples/slides/scene.usda -O0 -o ours.usda
python -m plenum diff ours.usda expected.usda
```
`-O0`을 쓰는 이유: 죽은 레코드 제거(패스 2)는 결과 장면은 같지만 `visibility = "inherited"` 같은 줄을 지우므로, usdcat 출력과 줄 단위로 맞추려면 끈다.
`diff`는 텍스트가 아니라 prim 트리와 속성 값을 비교한다 (3.0과 3을 같게 봄).

**주의:** 과제의 강도 순서는 실제 USD와 다르다(5절). subLayer와 reference가 같은 값을 두고 충돌하는 장면에서는 usdcat과 결과가 다른 것이 정상이다. 수업 예제는 그런 충돌이 없어서 같아야 한다.

---

## 2. 폴더 구조

```
plenum/
  diagnostics.py     오류·경고 모음
  lexer.py           1. 어휘 분석
  ast_nodes.py       2. AST 노드 정의 + 출력
  parser.py          2. 구문 분석 (재귀 하강 + 오류 복구)
  semantic.py        3. 의미 분석 (파일 단위, 경로 기반 심볼 테이블, 스키마)
  ir.py              4. IR 생성 (AST → 파일별 opinion 기록)
  compose.py         5. Composition (subLayers / references / variantSet + 강도 순서)
  stage_checks.py    5.5 합성 후 의미 검사 (rel, xformOpOrder, Mesh)
  evaluate.py        6. 함수 평가 (순수 함수, 의존성 분석, 단위 검사)
  validate.py        7. 도메인 검증 (슬롯, 전력, 작업 배정)
  records.py         7.5 레코드 리스트로 평탄화
  optimize.py        8. 최적화 패스 2개
  backends/usda.py   9-1. 백엔드: .usda
  backends/obj.py    9-2. 백엔드: .obj (3D 모델)
  report.py          검증 보고서
  diff.py            usdcat 결과 비교 도구
  compiler.py        파이프라인 드라이버 + plan(what-if)
  __main__.py        명령줄
examples/slides/      수업 자료 예제 (geom, scene, overrides)
examples/datacenter/  데이터센터 데모
examples/errors/      오류 데모
tests/test_stages.py  단계별 테스트 63개
docs/grammar.md       문법(EBNF), 토큰, 타입, 내장함수
docs/LLM_USAGE.md     LLM 사용 기록
```

**읽는 순서 추천:** `examples/slides` → `lexer.py` → `parser.py` → `semantic.py` → `ir.py` → `compose.py` → `evaluate.py` → `records.py` → `optimize.py` → `backends/`. 각 파일 맨 위 설명(docstring)에 그 단계의 역할과 핵심 아이디어를 적어 두었다.

---

## 3. 데모 시나리오 (datacenter)

| 파일 | 역할 | 들어 있는 것 |
|---|---|---|
| `classes/server.usda` | 서버 클래스 | Xform + Cube(본체) + Sphere(상태등), variantSet `spec` = cpu / gpu (사양과 본체 크기가 바뀜) |
| `classes/rack.usda` | 랙 클래스 | `totalU`, `powerLimit`, 함수로 정의한 `used`, `headroom`, `machines`, `check:power` |
| `facility.usda` | 시설팀 (subLayer) | Room1(Scope), 랙 A1·A2(rack 클래스 reference), 케이블 트레이(Mesh) |
| `ops.usda` | 운영팀 (subLayer) | 서버 com5~com8 (server 클래스 reference + 사양 선택 + 슬롯) |
| `jobs.usda` | 작업팀 (subLayer) | 작업 TrainLLM, WebAPI → 서버 배정 (`rel target`) |
| `snapshot.usda` | 모니터링 스냅샷 (subLayer) | com6의 `cpuUsage = 87.5` |
| `dc.usda` | 루트 | 위 레이어를 쌓고, `usage()`로 스냅샷을 읽는 모니터 규칙 |
| `whatif.usda` | what-if | dc.usda 위에 "com5를 gpu로" 한 줄만 덮어씀 |

핵심 장면: **whatif.usda의 variant 선택 한 줄**이 오류 두 개를 만든다.
gpu는 2U라서 com5(U1–2)가 com6(U2–3)과 겹치고, 랙 전력이 1500+1500+400 = 3400 W로 한도 3000 W를 넘는다.
각 팀 파일은 따로 보면 아무 문제가 없다. 합쳤을 때만 드러나는 문제다. `.obj`를 3D 뷰어로 열면 겹친 서버가 실제로 보인다.

```
error E302: check 'power' failed at </DC/Room1/A1>: fits(used, powerLimit)
    used = sum(children.draw) = 3400 W  ← classes/rack.usda:13:5 [REFERENCE, ...]
        com5     1500 W     ← classes/server.usda:... [VARIANT, variant spec=gpu selected at whatif.usda:14:44]
        com6     1500 W     ← classes/server.usda:... [VARIANT, variant spec=gpu selected at ops.usda:20:44]
        com7     400 W      ← classes/server.usda:... [VARIANT, variant spec=cpu selected at ops.usda:28:44]
    powerLimit = 3000 W  ← classes/rack.usda:11:5 [REFERENCE, ...]
```

---

## 4. 단계별 설명 (발표 때 이대로 설명하면 된다)

### 1. Lexer (`lexer.py`)
문자를 하나씩 읽어 토큰으로 자른다. 토큰마다 줄·열을 기억해서 모든 오류 메시지가 위치를 가리킨다.
`@...@`는 ASSET, `<...>`는 PATH, `check:power`처럼 콜론으로 이어진 이름은 IDENT 하나. usdcat이 쓰는 `"""..."""` 문자열도 읽는다.
오류 복구: 닫히지 않은 문자열(L001)은 줄 끝에서 끝난 것으로 보고 토큰을 만든다. 토큰을 버리면 파서가 엉뚱한 오류를 연달아 내기 때문.

### 2. Parser (`parser.py`)
재귀 하강 파서: `docs/grammar.md`의 규칙 하나가 메서드 하나. 결과 AST는 **언어 구조 기준**(Layer, PrimSpec, VariantSetSpec, Property, Expr)이다. 어떤 prim이 서버인지는 reference를 해석해 봐야 알 수 있으므로 파서는 모른다.
오류 복구: 패닉 모드(다음 줄의 문장 시작까지 건너뜀) + 구 단위 복구(파일 끝까지 `}`가 없으면 있었던 것처럼 처리).

### 3. Semantic (`semantic.py`)
**경로 기반 심볼 테이블:** 파일의 모든 prim·속성을 전체 경로(`/R/s.slot`)로 등록한다. 같은 경로가 두 번이면 중복(E104, E109). variant 본문은 `/Server{spec=gpu}.draw`처럼 별도 이름공간.
**스키마:** prim 타입별로 쓸 수 있는 속성 이름과 타입(Cube.size는 double, Scope는 변환 없음 등) + Plenum 데이터센터 속성(slot, draw ...). 스키마에 없는 이름은 `custom` 키워드로 사용자 정의임을 밝혀야 하고, 아니면 E112(비슷한 이름 제안).
이 단계는 파일 하나만 보고 판단할 수 있는 것만 검사한다.

### 4. IR (`ir.py`)
트리(AST)를 평평한 기록 목록으로 바꾼다. 기록 하나 = opinion 하나 = "이 파일이 이 경로에 대해 이런 값을 말한다". variant 안의 기록에는 `{spec=gpu}` 꼬리표가 붙는다.

### 5. Composition (`compose.py`) ← 과제의 핵심
1. 루트(LOCAL) + subLayers(SUBLAYER)를 재귀적으로 모아 레이어 스택을 만든다. 순환이면 E203.
2. 각 레이어의 기록을 stage 경로에 접붙인다(graft).
3. REF 기록을 만나면 대상 파일의 대상 prim 아래 내용을 현재 prim 아래로 접붙인다. 경로가 바뀐다: `/Bottle/Body` → `/World/Line1/Slot_A/Body`. (REFERENCE)
4. variant 기록은 보류했다가, 그 prim의 선택이 정해지면 선택된 것만 적용한다. (VARIANT)
5. reference와 variant가 서로를 새로 만들 수 있으므로 변화가 없을 때까지 3–4를 반복(fixpoint).
6. 속성마다 가장 강한 opinion을 고른다: **LOCAL > VARIANT > REFERENCE > SUBLAYER**. 같은 분류 안에서는 먼저 붙은 것이 강하다.

### 5.5 합성 후 의미 검사 (`stage_checks.py`)
rel 대상, xformOpOrder, Mesh 위상은 **합성 후에만** 판단할 수 있다. 예: xformOpOrder는 루트에, 실제 `xformOp:translate`는 다른 레이어에 있을 수 있다 (테스트 `test_xformop_order_from_another_layer_is_ok`).

### 6. Evaluation (`evaluate.py`)
`sum(children.draw)` 같은 함수 호출을 값으로 계산한다. **composition 다음이어야 하는 이유:** `draw`가 400인지 1500인지는 variant 선택이 끝나야 알 수 있다.
의존성 분석(깊이 우선, 계산 중인 값을 다시 만나면 E401 순환), 메모이제이션(값은 한 번 정해지면 안 바뀜), 단위 검사(E404).

### 7. Validation (`validate.py`)
가진 속성으로 역할을 판단한다(`totalU`면 랙, `slot`이면 장비, `target`+`reqCores`면 작업).
슬롯 겹침(E301), check 실패(E302), 랙 높이 초과(E303), 작업 과부하(E305), 서버가 아닌 대상(E306), 다운된 서버(E307). 오류마다 값을 정한 파일·줄·분류·variant 선택 위치를 함께 보여준다.

### 7.5 레코드 리스트 (`records.py`)
stage를 깊이 우선 순서의 평평한 목록으로 바꾼다. 4단계 IR과 차이: IR은 파일마다 모든 opinion(충돌 포함), 레코드는 장면 전체에 속성마다 이긴 값 하나.

### 8. 최적화 패스 2개 (`optimize.py`)
- **패스 1. 상수 접기:** `sum(children.draw)` → `2300`. 모든 내장함수가 순수 함수라서 컴파일 시점에 계산해도 결과가 같다.
- **패스 2. 죽은 레코드 제거 (dead code elimination):** 결과에 영향이 없는 레코드 삭제.
  xformOpOrder에 없는 xformOp(USD가 적용하지 않음 = dead store), 기본값과 같은 속성(`visibility = "inherited"`), 값 없는 선언, 빈 over prim(반복 적용).
- `-O0`은 패스 1만, `-O1`(기본)은 둘 다. `emit records`로 패스마다 무엇이 바뀌었는지 로그를 볼 수 있다.

### 9. 백엔드 2개 (`backends/`)
같은 레코드 리스트를 받아 다른 출력을 만든다 (C 컴파일러의 x86 / ARM 백엔드와 같은 구조).
- **usda:** 합쳐진 단일 .usda. composition 정보 없음, 함수 호출 없음 → 순수 miniUSD.
- **obj:** 3D 모델. Cube·Sphere·Mesh를 다면체로 만들고, xformOpOrder 순서로 translate·scale을 합성해 월드 좌표를 계산한다. invisible은 자식까지 숨긴다. Plenum 규칙: `slot` 속성은 (slot−1)×0.1만큼 위로 올려 랙에 쌓인 모습이 된다.

---

## 5. 설계 결정 (질문받기 좋은 부분)

**함수형 특징은 어디에?** 값을 숫자 대신 함수 조합으로 정의한다(`fits(used, powerLimit)`, `used = sum(children.draw)`). 대입·반복문·값 변경이 없고, 같은 입력 파일이면 항상 같은 결과. 그래서 상수 접기 최적화가 안전하다. 스냅샷이 바뀌면 데이터를 고치는 게 아니라 새 입력으로 다시 컴파일한다.

**확장 문법은 최소한으로.** USD에 없는 것은 "함수 호출식" 하나뿐. 검사 규칙은 USD식 이름공간 속성 `bool check:power`, 단위는 USD 표준 메타데이터 `customData = {string unit = "W"}`로 표현했다. 백엔드 출력은 순수 miniUSD.

**과제 강도 순서 vs 실제 USD.** 실제 OpenUSD에서는 subLayer가 루트와 같은 L(local)로 취급되어 reference보다 강하다. 과제 규칙에서는 subLayer가 가장 약하다. 그래서
- 클래스 파일(reference 대상)에는 인스턴스별 값(슬롯)이나 **기본 variant 선택을 두지 않는다.** 두면 ops.usda(subLayer)의 선택이 가려진다.
- reference가 subLayer 값을 가리면 W201 경고로 알려준다.

**규칙을 클래스에 한 번만.** `check:power`는 rack.usda에 한 번 적었다. `children`은 합성된 결과의 자식이라 다른 팀이 ops.usda에서 꽂은 서버까지 포함되므로, 모든 랙 인스턴스에 같은 규칙이 자동 적용된다.

**검사를 두 단계로 나눈 이유.** 파일 하나로 판단 가능한 것(타입, 이름)은 3단계에서, 합쳐야 판단 가능한 것(rel 대상, xformOpOrder, Mesh 인덱스)은 5.5단계에서. 3단계에서 rel 대상을 검사하면 다른 팀 파일에 정의된 대상을 "없다"고 잘못 보고하게 된다.

---

## 6. 오류 코드

| 단계 | 코드 | 의미 |
|---|---|---|
| Lexer | L001–L005 | 닫히지 않은 문자열 / 알 수 없는 문자 / 닫히지 않은 경로 `<` / 닫히지 않은 asset `@` / 잘못된 숫자 |
| Parser | P001 / P002 | 문법 오류 / 파일 끝까지 `}` 없음 |
| Semantic | E101 | 5가지 외의 prim 타입 |
| | E102 | 타입 불일치 (리터럴, 스키마, 함수 결과) |
| | E104 / E109 | prim 이름 중복 / 속성 이름 중복 |
| | E105 | 도메인 범위 위반 (slot ≥ 1 등) |
| | E106 / E110 | 없는 내장함수 / 인자 수 틀림 |
| | E107 / E108 / E111 | def에 타입 없음 / 없는 속성 타입 / rel 경로가 절대경로 아님 |
| | E112 | 모르는 속성 이름 (custom 아님), Scope에 변환 |
| | E113 | 허용되지 않은 값 (visibility, purpose, status) |
| | W103 | variantSets 메타데이터에 없는 variantSet |
| Composition | E201 / E202 / E203 / E204 / E205 | 파일 없음 / 없는 variant / 순환 / reference 대상 없음 / 레이어마다 다른 타입 |
| | W201 / W202 / W203 | subLayer 값이 reference에 가려짐 / over만 있는 prim / variant 선택 없음 |
| Stage checks | E206 / E207 / E208 / E209 | rel 대상 없음 / xformOpOrder의 op 없음 / Mesh 면 개수 불일치 / Mesh 인덱스 범위 밖 |
| Evaluation | E401 / E402 / E403 / E404 | 순환 계산 / usage 대상 없음 / 없는 속성 참조 / 단위 불일치 |
| Validation | E301 / E302 / E303 | 슬롯 겹침 / check 실패 / 랙 높이 초과 |
| | E305 / E306 / E307 | 작업 과부하 / 작업 대상이 서버 아님 / 다운된 서버에 배정 |

---

## 7. 현재 한계와 확장 아이디어

- 이 환경에서는 usdcat을 실행할 수 없어서, usdcat 결과와의 실제 비교는 본인 PC에서 해야 한다(1절). 비교 도구와 테스트는 준비되어 있다.
- Mesh와 랙의 공간 간섭 검사는 없다. 회전(rotate)은 출력만 하고 .obj 계산에는 쓰지 않는다.
- reference 대상 파일의 subLayers는 따라가지 않는다. payload, inherits, specializes는 과제 범위 밖.
- variant 선택이 반복 중에 나중에 바뀌는 드문 경우(이미 적용한 variant 이후에 더 강한 선택이 새로 들어오는 경우)는 처리하지 않는다.
- 확장 후보: 같은 하위 트리를 공유하는 세 번째 최적화(common subexpression elimination에 해당하는 instancing), `count` 반복 생성 문법, 대체 슬롯 추천.

# Plenum

**An OpenUSD-based Functional Configuration Language for Datacenters, Inspired by HCL**

miniUSD 파일 하나를 읽어 **IR(파일 단위 opinion 기록 목록)까지** 만드는 컴파일러 프런트엔드.
Lexer → Parser → Semantic → IR의 4단계로 이루어진다.
Python 3.10 이상, 외부 라이브러리 없음 (테스트만 pytest).

> 이 브랜치(`ir-only`)는 목표를 IR 생성까지로 좁힌 버전이다. composition, 평가, 검증,
> 최적화, 백엔드(.usda/.obj) 단계는 `main` 브랜치에 있다.

---

## 1. 바로 실행해 보기

프로젝트 루트(이 README가 있는 폴더)에서 실행한다.

```bash
# 파일 하나를 IR로 컴파일 (표준 출력 또는 -o 파일)
python -m plenum build examples/datacenter/classes/server.usda
python -m plenum build examples/datacenter/ops.usda -o ops.ir

# 오류 데모: 한 번 실행으로 lexer·parser·semantic 오류를 모두 보고 (종료 코드 1)
python -m plenum build examples/errors/broken.usda -o /dev/null

# 단계별 중간 결과
python -m plenum emit tokens  examples/datacenter/ops.usda              # 1
python -m plenum emit ast     examples/datacenter/classes/server.usda   # 2
python -m plenum emit symbols examples/datacenter/classes/server.usda   # 3
python -m plenum emit ir      examples/datacenter/classes/server.usda   # 4

# 테스트
python -m pytest -q
```

파이썬에서 쓰기:

```python
from plenum import compile_file
r = compile_file("examples/datacenter/classes/server.usda")
r.ir          # list[IRRecord]
r.diags       # 오류·경고
print(r.dump())
```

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
  compiler.py        파이프라인 드라이버 (compile_file / compile_text)
  __main__.py        명령줄
examples/             예제 .usda 파일 (slides, datacenter, errors)
tests/test_stages.py  단계별 테스트
docs/grammar.md       문법(EBNF), 토큰, 타입, 내장함수
docs/LLM_USAGE.md     LLM 사용 기록
```

**읽는 순서 추천:** `examples/slides` → `lexer.py` → `parser.py` → `semantic.py` → `ir.py`.
각 파일 맨 위 설명(docstring)에 그 단계의 역할과 핵심 아이디어를 적어 두었다.

---

## 3. 단계별 설명

### 1. Lexer (`lexer.py`)
문자를 하나씩 읽어 토큰으로 자른다. 토큰마다 줄·열을 기억해서 모든 오류 메시지가 위치를 가리킨다.
`@...@`는 ASSET, `<...>`는 PATH, `check:power`처럼 콜론으로 이어진 이름은 IDENT 하나. `"""..."""` 문자열도 읽는다.
오류 복구: 닫히지 않은 문자열(L001)은 줄 끝에서 끝난 것으로 보고 토큰을 만든다. 토큰을 버리면 파서가 엉뚱한 오류를 연달아 내기 때문.

### 2. Parser (`parser.py`)
재귀 하강 파서: `docs/grammar.md`의 규칙 하나가 메서드 하나. 결과 AST는 언어 구조 기준(Layer, PrimSpec, VariantSetSpec, Property, Expr)이다.
오류 복구: 패닉 모드(다음 줄의 문장 시작까지 건너뜀) + 구 단위 복구(파일 끝까지 `}`가 없으면 있었던 것처럼 처리).

### 3. Semantic (`semantic.py`)
**경로 기반 심볼 테이블:** 파일의 모든 prim·속성을 전체 경로(`/R/s.slot`)로 등록한다. 같은 경로가 두 번이면 중복(E104, E109). variant 본문은 `/Server{spec=gpu}.draw`처럼 별도 이름공간.
**스키마:** prim 타입별로 쓸 수 있는 속성 이름과 타입 + Plenum 데이터센터 속성(slot, draw ...). 스키마에 없는 이름은 `custom` 키워드로 사용자 정의임을 밝혀야 하고, 아니면 E112(비슷한 이름 제안).
파일 하나만 보고 판단할 수 있는 것만 검사한다.

### 4. IR (`ir.py`) ← 이 컴파일러의 최종 출력
트리(AST)를 평평한 기록 목록으로 바꾼다. 기록 하나 = opinion 하나 = "이 파일이 이 경로에 대해 이런 말을 한다".

```
PRIM  /DC/Room1/A1/com5                def Xform                ops.usda:10:13
REF   /DC/Room1/A1/com5                @./classes/server.usda@  ops.usda:11:30
VSEL  /DC/Room1/A1/com5                spec = cpu               ops.usda:12:44
ATTR  /DC/Room1/A1/com5.slot           int 1                    ops.usda:15:17
VSET  /Server                          spec: gpu                server.usda:42:9
ATTR  /Server.draw {spec=gpu}          double 1500 [W]          server.usda:45:13
```

| op | 뜻 | data |
|---|---|---|
| PRIM | prim 선언 (def/over/class) | specifier, type |
| ATTR | 속성 opinion | prop (AST Property: 타입, 값, customData) |
| REF | reference | asset, target |
| VSEL | variant 선택 | set, variant |
| VSET | variant 정의 존재 | set, variant |

- 경로는 **파일 안의 경로**다. 다른 파일과 합쳤을 때의 최종 경로는 정하지 않는다.
- 같은 속성에 대한 opinion이 여러 개여도 **고르지 않고 모두 남긴다**.
- variant 본문 안의 기록에는 `variant = ((소유 prim, set, variant), ...)` 꼬리표가 붙는다 (출력의 `{spec=gpu}`).

---

## 4. 오류 코드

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

오류가 있어도 IR은 만들어지며, 오류가 하나라도 있으면 종료 코드는 1이다.

---

## 5. 범위 밖

여러 파일을 합쳐야 알 수 있는 검사(rel 대상 존재, 없는 variant 선택, reference 순환, Mesh 인덱스 범위 등)는
composition 이후 단계의 일이라 이 컴파일러에서는 하지 않는다. `build`는 입력 파일 하나만 컴파일하고
subLayers / references가 가리키는 파일은 따라가지 않는다.

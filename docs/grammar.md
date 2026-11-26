# Plenum 문법

miniUSD(.usda의 부분집합)에 **함수 호출식 하나**만 더한 문법이다.

**문법의 원본은 [`plenum/grammar.lark`](../plenum/grammar.lark)** 이다. [Lark](https://github.com/lark-parser/lark)
문법 형식으로 적혀 있고, 이 파일 하나로 lexer(토큰 규칙)와 parser(LALR(1) 표)가 함께 만들어진다.
아래는 읽기 쉽게 줄인 요약이다. `x*`는 0번 이상, `x?`는 생략 가능, `|`는 선택.

```
start          : layer_meta? prim*
layer_meta     : "(" (meta_entry sep*)* ")"            subLayers, defaultPrim, doc ...
meta_entry     : IDENT "=" meta_value

prim           : specifier IDENT? STRING prim_meta? body
specifier      : "def" | "over" | "class"
prim_meta      : "(" (listop? IDENT "=" meta_value sep*)* ")"   references, variants, variantSets ...
listop         : "prepend" | "append" | "add" | "delete"
body           : "{" (prim | variant_set | property)* "}"
variant_set    : "variantSet" STRING "=" "{" (STRING body)* "}"

property       : ("uniform" | "custom")* (attribute | relationship)
attribute      : type_name IDENT ("=" expr)? attr_meta?
type_name      : IDENT ("[" "]")?                      int, double3, token[] ...
attr_meta      : "(" (meta_entry sep*)* ")"            customData = {string unit = "W"}
relationship   : "rel" IDENT ("=" (PATH | list))?

expr           : literal
               | IDENT "(" args? ")"                   Plenum 확장: 내장함수 호출
               | IDENT "." IDENT                       children.draw
               | IDENT                                 같은 prim의 다른 속성
literal        : NUMBER | STRING | PATH | "true" | "false" | ASSET PATH?
               | "(" args? ")"                         (0, 2.5, 0)
               | "[" args? "]"                         [1, 2, 3]
args           : expr ("," expr)* ","?
meta_value     : literal | dict | IDENT                맨 이름은 문자열로 취급
dict           : "{" ((IDENT)? IDENT "=" meta_value sep*)* "}"
sep            : "," | ";"
```

메타데이터는 문법에서 `IDENT = 값` 하나로 일반화했다. `references`, `variants`, `variantSets`,
`subLayers`, `defaultPrim`, `customData`처럼 뜻이 있는 항목은 `ast_builder.py`가 골라내고,
값의 모양이 틀리면 P001로 보고한다. 이 이름들을 키워드로 만들지 않았기 때문에 속성 이름 등으로 써도 된다.

LALR 충돌은 하나뿐이다. `double x = y (customData = ...)`처럼 이름 뒤에 `(`가 오면
함수 호출로 읽는다(shift 우선). 속성 메타데이터를 쓰려면 값이 이름이 아니어야 한다.

## 토큰

| 토큰 | 예 | 비고 |
|---|---|---|
| IDENT | `slot`, `xformOp:translate`, `check:power` | `:`로 이어진 이름공간 이름도 한 토큰 |
| KW | `def` `over` `class` `rel` `uniform` `custom` `variantSet` `true` `false` `prepend` `append` `add` `delete` | IDENT와 우선순위가 같은 문자열 터미널이라 Lark가 IDENT로 읽은 뒤 키워드로 바꿔 준다 |
| INT / FLOAT | `42`, `-1`, `0.05`, `1e3` | 문법에서는 NUMBER 하나, lexer.py가 int/float로 나눈다 |
| STRING | `"Server"` | |
| ASSET | `@./classes/rack.usda@` | |
| PATH | `</DC/Room1/A1>` | |
| PUNCT | `( ) { } [ ] = , . ;` | |
| 주석 | `# ...` | 줄 끝까지. `#usda 1.0` 헤더도 주석으로 처리 |

## 값 타입

`int float double string token bool asset`, 3요소 벡터 `float3 double3 color3f point3f normal3f vector3f`, 그리고 각각의 배열(`int[]`, `point3f[]` ...), 관계 `rel`.

## 내장함수 (모두 순수 함수)

| 함수 | 의미 | 결과 |
|---|---|---|
| `sum(children.x)` | 자식들의 x 합 | 숫자 (단위 유지) |
| `max(children.x)` / `min(children.x)` | 최대 / 최소 | 숫자 |
| `count(children.x)` | x를 가진 자식 수 | 정수 |
| `fits(a, b)` | a ≤ b 인가 | bool |
| `remaining(a, b)` | b − a | 숫자 |
| `usage(</경로>, "속성")` | 다른 prim의 속성 값 읽기 (스냅샷용) | 숫자 |

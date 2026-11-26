# Plenum 문법 (EBNF)

miniUSD(.usda의 부분집합)에 **함수 호출식 하나**만 더한 문법이다.
`{ x }`는 0번 이상 반복, `[ x ]`는 생략 가능, `|`는 선택.

```ebnf
layer          = [ layer_meta ] { prim } ;
layer_meta     = "(" { layer_meta_item } ")" ;
layer_meta_item= "subLayers" "=" "[" ASSET { "," ASSET } "]"
               | "defaultPrim" "=" STRING
               | IDENT "=" meta_value ;                 (* doc 등: 읽고 무시 *)

prim           = specifier [ PRIM_TYPE ] STRING [ prim_meta ] "{" { prim_item } "}" ;
specifier      = "def" | "over" | "class" ;
PRIM_TYPE      = "Xform" | "Scope" | "Mesh" | "Cube" | "Sphere" ;   (* 의미 분석에서 검사 *)

prim_meta      = "(" { [ list_op ] prim_meta_item } ")" ;
list_op        = "prepend" | "append" | "add" | "delete" ;
prim_meta_item = "references" "=" ( reference | "[" reference { "," reference } "]" )
               | "variants" "=" "{" { [ "string" ] IDENT "=" STRING } "}"
               | "variantSets" "=" ( STRING | "[" STRING { "," STRING } "]" )
               | IDENT "=" meta_value ;
reference      = ASSET [ PATH ] ;                       (* @./rack.usda@</Rack> *)

prim_item      = prim | variant_set | property ;
variant_set    = "variantSet" STRING "=" "{" { STRING "{" { prim_item } "}" } "}" ;

property       = [ "uniform" | "custom" ] ( attribute | relationship ) ;
attribute      = TYPE IDENT [ "=" expr ] [ attr_meta ] ;
TYPE           = IDENT [ "[" "]" ] ;                    (* int, double3, token[] ... *)
attr_meta      = "(" { IDENT "=" meta_value } ")" ;     (* customData = {string unit = "W"} *)
relationship   = "rel" IDENT [ "=" ( PATH | "[" PATH { "," PATH } "]" ) ] ;

expr           = literal
               | IDENT "(" [ expr { "," expr } ] ")"    (* Plenum 확장: 내장함수 호출 *)
               | IDENT "." IDENT                        (* children.draw *)
               | IDENT ;                                (* 같은 prim의 다른 속성 *)
literal        = INT | FLOAT | STRING | "true" | "false" | PATH | ASSET
               | "(" expr { "," expr } ")"              (* (0, 2.5, 0) *)
               | "[" [ expr { "," expr } ] "]" ;        (* [1, 2, 3] *)
meta_value     = literal | ASSET [ PATH ] | IDENT
               | "{" { [ IDENT ] IDENT "=" meta_value } "}" ;
```

## 토큰

| 토큰 | 예 | 비고 |
|---|---|---|
| IDENT | `slot`, `xformOp:translate`, `check:power` | `:`로 이어진 이름공간 이름도 한 토큰 |
| KW | `def` `over` `class` `rel` `uniform` `custom` `variantSet` `true` `false` | |
| INT / FLOAT | `42`, `-1`, `0.05`, `1e3` | |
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

# Plenum grammar

Plenum is a small part of USD's text format (`.usda`), cut down to what a datacenter needs, plus **one new kind
of expression: a call to a built-in function** (`sum(children.draw)`).

**The grammar's source is [`plenum/grammar.lark`](../plenum/grammar.lark).** It is written in
[Lark](https://github.com/lark-parser/lark)'s format, and that one file builds both the lexer (token rules) and
the LALR(1) parser. Below is a shorter version for reading. `x*` = zero or more, `x?` = optional, `|` = or.

```
start          : layer_meta? prim*
layer_meta     : "(" (IDENT "=" meta_value sep*)* ")"          subLayers, defaultPrim, doc
prim           : specifier IDENT? STRING prim_meta? body       def Rack "A1" (...) { ... }
specifier      : "def" | "over" | "class"
prim_meta      : "(" (IDENT "=" meta_value sep*)* ")"          references, variants, variantSets
body           : "{" (prim | variant_set | property)* "}"
variant_set    : "variantSet" STRING "=" "{" (STRING body)* "}"

property       : "custom"? (attribute | relationship)
attribute      : IDENT IDENT ("=" expr)? attr_meta?            type name, attribute name
attr_meta      : "(" (IDENT "=" meta_value sep*)* ")"          customData = {string unit = "W"}
relationship   : "rel" IDENT ("=" (PATH | list))?

expr           : literal
               | IDENT "(" args? ")"                           call of a built-in function
               | IDENT "." IDENT                               children.draw
               | IDENT                                         another attribute of the same prim
literal        : NUMBER | STRING | PATH | "true" | "false" | ASSET PATH? | "[" args? "]"
args           : expr ("," expr)* ","?
meta_value     : literal | dict | IDENT
dict           : "{" (IDENT? IDENT "=" meta_value sep*)* "}"
sep            : "," | ";"
```

Metadata is one general rule, `IDENT = value`. `ast_builder.py` picks out the entries that mean something
(`references`, `variants`, `variantSets`, `subLayers`, `defaultPrim`, `customData`) and reports `SYN005` if the
value has the wrong shape. These names are not keywords, so they can still be used as names.

There is one LALR conflict: in `double x = y (customData = ...)` a `(` after a name is read as a function call
(shift wins). To write attribute metadata, the value must not be a bare name (bare names are not allowed as values
anyway, `SEM304`).

Removed from USD on purpose: `uniform`, list operations (`prepend`, `append`, `add`, `delete`), tuples like
`(0, 1, 0)`, array types like `int[]`, and every geometry or transform schema.

## Tokens

| Kind | Example | Note |
|---|---|---|
| IDENT | `slot`, `check:power` | a namespaced name (`check:...`) is one token |
| KW | `def` `over` `class` `rel` `custom` `variantSet` `true` `false` | Lark reads them as IDENT first, then turns them into keywords |
| INT / FLOAT | `42`, `-1`, `0.05`, `1e3` | one NUMBER terminal in the grammar; `lexer.py` decides int or float |
| STRING | `"Server"`, `"""doc"""` | |
| ASSET | `@./classes/rack.usda@` | a file |
| PATH | `</DC/Room1/A1>` | a prim |
| PUNCT | `( ) { } [ ] = , . ;` | |
| comment | `# ...` | to the end of the line; the `#usda 1.0` header is a comment too |

## Prim types and their schema

| Type | Attributes (value type) | Can be placed inside |
|---|---|---|
| `Datacenter` | `powerLimit`, `used`, `headroom` (double) | `Group` |
| `Room` | `powerLimit`, `used`, `headroom` (double) | `Datacenter`, `Group` |
| `Rack` | `totalU`, `machines` (int); `powerLimit`, `used`, `headroom` (double) | `Room`, `Group` |
| `Server` | `slot`, `heightU`, `cores`, `memoryGB` (int); `draw`, `cpuUsage` (double); `status` (string: `up`, `down`, `maintenance`) | `Rack` |
| `Job` | `reqCores`, `reqMemoryGB` (int); `target` (rel) | `Group` |
| `Group` | (none; for grouping and `custom` attributes) | `Datacenter`, `Room`, `Group` |

- Any prim may have rules named `check:<name>` of type `bool`.
- Servers in one rack must not share a slot (`SEM501`) and must fit under `totalU` (`SEM502`). A job's `target` must be a `Server` (`SEM503`).
- Other names must be marked `custom` (`custom double loadLimit = 90`, `custom rel backupOf = </S2>`).
- A prim at the top of a file can be any type (class files such as `classes/server.usda`).
- An `over` prim has no type, so it may use any attribute from any schema, and its children are not checked
  for placement.

Value types: `int`, `double`, `string`, `bool`, and `rel` for relationships.
An `int` value is accepted where a `double` is expected and converted (`3000` → `3000.0`); the IR shows this.

## Built-in functions (all pure)

| Function | Arguments | Result |
|---|---|---|
| `sum(children.x)` / `max(children.x)` / `min(children.x)` | `children.<attribute>` | double |
| `count(children.x)` | `children.<attribute>` | int |
| `fits(a, b)` | two numbers: is a ≤ b? | bool |
| `remaining(a, b)` | two numbers: b − a | double |
| `usage(</path>, "attr")` | a prim path and an attribute name (reads a monitoring snapshot) | double |

A number argument is a number literal, the name of a numeric attribute of the same prim, or a call that returns a
number. Names are looked up in the same prim (inside a variant: the variant first, then the prim).

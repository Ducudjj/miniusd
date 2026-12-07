# Error codes

Every error is printed on one line:

```
file:line:col: error[CODE]: message
```

The program exits with code **2** when there is any error. Nothing else is printed in that case.

The first three letters of a code say **which phase found the error**:

| Prefix | Phase | Module |
|---|---|---|
| `FIL` | reading the input file | `plenum/compiler.py` |
| `LEX` | lexical analysis | `plenum/lexer.py` |
| `SYN` | syntax analysis | `plenum/parser.py`, `plenum/ast_builder.py` |
| `SEM` | semantic analysis | `plenum/semantic.py` |

`SEM` codes are grouped: `SEM1xx` names and prims, `SEM2xx` types and values, `SEM3xx` built-in functions,
`SEM4xx` variants, `SEM5xx` datacenter rules.

The `SEM5xx` rules run last, only when the other semantic checks found no error. Functions are not computed, so they
use only numbers written in the file. A value they do not know (a function call, a value from a referenced file or a
variant, a target in another file) is skipped, and an unknown `heightU` counts as 1: only certain mistakes are errors.

A phase that finds errors stops the compiler after that phase, so the next phase never sees a broken program.

Every code below has a small program in [`tests/errors/`](../tests/errors/) that makes it happen
(`FIL001` is run on a file that does not exist). `tests/test_cli.py` checks that each listed code really
happens, and that the compiler cannot print a code that is missing from this list.

| Code | Meaning | Example |
|---|---|---|
| FIL001 | The input file cannot be opened (missing, no permission). | run on a missing file |
| FIL002 | The input is not a text file (invalid UTF-8 or NUL bytes). | [`FIL002.usda`](../tests/errors/FIL002.usda) |
| LEX001 | A string has no closing quote before the end of the line. | [`LEX001.usda`](../tests/errors/LEX001.usda) |
| LEX002 | A character that is not part of the language (`$`, `?`, ...). | [`LEX002.usda`](../tests/errors/LEX002.usda) |
| LEX003 | A prim path `<...>` has no closing `>`. | [`LEX003.usda`](../tests/errors/LEX003.usda) |
| LEX004 | An asset path `@...@` has no closing `@`. | [`LEX004.usda`](../tests/errors/LEX004.usda) |
| LEX005 | A malformed number such as `1.2.3`. | [`LEX005.usda`](../tests/errors/LEX005.usda) |
| SYN001 | Syntax error: a token appears where the grammar does not allow it. | [`SYN001.usda`](../tests/errors/SYN001.usda) |
| SYN002 | A `{` is never closed before the end of the file (one error per open block). | [`SYN002.usda`](../tests/errors/SYN002.usda) |
| SYN003 | Empty program: no `def`, `over` or `class` (only spaces or comments). | [`SYN003.usda`](../tests/errors/SYN003.usda) |
| SYN004 | Prims are nested too deeply for the compiler (thousands of levels). | [`SYN004.usda`](../tests/errors/SYN004.usda) |
| SYN005 | Metadata with the wrong shape, e.g. `references = "rack.usda"` instead of `@./rack.usda@`. | [`SYN005.usda`](../tests/errors/SYN005.usda) |
| SEM101 | Unknown prim type (only `Datacenter`, `Room`, `Rack`, `Server`, `Job`, `Group`). | [`SEM101.usda`](../tests/errors/SEM101.usda) |
| SEM102 | `def` without a prim type. | [`SEM102.usda`](../tests/errors/SEM102.usda) |
| SEM103 | Two prims with the same name under one parent. | [`SEM103.usda`](../tests/errors/SEM103.usda) |
| SEM104 | Two attributes with the same name in one prim (or one variant). | [`SEM104.usda`](../tests/errors/SEM104.usda) |
| SEM105 | Undefined name: a function argument names an attribute that this prim does not declare. | [`SEM105.usda`](../tests/errors/SEM105.usda) |
| SEM106 | Attribute name not in the schema of this prim type and not marked `custom` (suggests a close name). | [`SEM106.usda`](../tests/errors/SEM106.usda) |
| SEM107 | A prim placed inside a type that cannot hold it, e.g. a `Server` directly inside a `Room`. | [`SEM107.usda`](../tests/errors/SEM107.usda) |
| SEM201 | Unknown value type (only `int`, `double`, `string`, `bool`, `rel`). | [`SEM201.usda`](../tests/errors/SEM201.usda) |
| SEM202 | A schema attribute declared with the wrong type, e.g. `int draw` (must be `double`). | [`SEM202.usda`](../tests/errors/SEM202.usda) |
| SEM203 | Type mismatch: the value (or the function result) does not fit the declared type. | [`SEM203.usda`](../tests/errors/SEM203.usda) |
| SEM204 | A datacenter value out of range (`slot`, `cores` ... must be >= 1; `draw`, `powerLimit` must not be negative). | [`SEM204.usda`](../tests/errors/SEM204.usda) |
| SEM205 | A value that is not allowed, e.g. `status` other than `up`, `down`, `maintenance`. | [`SEM205.usda`](../tests/errors/SEM205.usda) |
| SEM206 | A relationship target that is not an absolute prim path like `</DC/Room1/A1>`. | [`SEM206.usda`](../tests/errors/SEM206.usda) |
| SEM301 | Call to a built-in function that does not exist. | [`SEM301.usda`](../tests/errors/SEM301.usda) |
| SEM302 | Wrong number of arguments. | [`SEM302.usda`](../tests/errors/SEM302.usda) |
| SEM303 | Wrong kind of argument (`sum` needs `children.<attr>`, `fits` needs numbers, `usage` needs a path and a string). | [`SEM303.usda`](../tests/errors/SEM303.usda) |
| SEM304 | A bare name used as a value; names can only be function arguments. | [`SEM304.usda`](../tests/errors/SEM304.usda) |
| SEM401 | The selected variant does not exist in the variantSet. | [`SEM401.usda`](../tests/errors/SEM401.usda) |
| SEM402 | A variantSet that is not listed in the prim's `variantSets` metadata. | [`SEM402.usda`](../tests/errors/SEM402.usda) |
| SEM501 | Two servers in the same rack use overlapping slots (`slot` to `slot + heightU - 1`). | [`SEM501.usda`](../tests/errors/SEM501.usda) |
| SEM502 | A server does not fit in its rack: `slot + heightU - 1` is larger than `totalU`. | [`SEM502.usda`](../tests/errors/SEM502.usda) |
| SEM503 | A job's `target` is a prim in this file that is not a `Server`. | [`SEM503.usda`](../tests/errors/SEM503.usda) |

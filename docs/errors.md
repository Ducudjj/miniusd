# Error codes

Every error has one line: `file:line:col: error[CODE]: message`.
The program exits with code **2** when it has any error, and **0** when it only has warnings.

Every code below has a small program in `tests/errors/` that makes it happen.
`tests/test_errors_doc.py` checks that each listed code really fires, and that the
compiler cannot print a code that is missing from this list.

| Prefix | Phase |
|---|---|
| F | reading the file |
| L | lexer |
| P | parser |
| E1xx, E2xx | semantic analysis (names, types, schema, references) |
| E3xx | datacenter rules (slots, power, jobs) |
| E4xx | evaluating functions |
| W | warning (not an error) |

| Code | Phase | Meaning | Example program |
|---|---|---|---|
| F001 | file | The input file cannot be opened (missing, no permission). | (run on a file that does not exist) |
| F002 | file | The input is not a text file (invalid UTF-8 or NUL bytes). | [`tests/errors/F002.usda`](../tests/errors/F002.usda) |
| L001 | lex | A string has no closing quote before the end of the line. | [`tests/errors/L001.usda`](../tests/errors/L001.usda) |
| L002 | lex | A character that is not part of the language (`$`, `?`, a lone `:` ...). | [`tests/errors/L002.usda`](../tests/errors/L002.usda) |
| L003 | lex | A prim path `<...>` has no closing `>`. | [`tests/errors/L003.usda`](../tests/errors/L003.usda) |
| L004 | lex | An asset path `@...@` has no closing `@`. | [`tests/errors/L004.usda`](../tests/errors/L004.usda) |
| L005 | lex | A malformed number such as `1.2.3`. | [`tests/errors/L005.usda`](../tests/errors/L005.usda) |
| P001 | parse | Syntax error: a token appears where the grammar does not allow it. | [`tests/errors/P001.usda`](../tests/errors/P001.usda) |
| P002 | parse | A `{` is never closed before the end of the file. | [`tests/errors/P002.usda`](../tests/errors/P002.usda) |
| P003 | parse | Empty program: no `def` (only spaces or comments). | [`tests/errors/P003.usda`](../tests/errors/P003.usda) |
| P004 | parse | Nesting is too deep for the compiler (thousands of levels). | [`tests/errors/P004.usda`](../tests/errors/P004.usda) |
| P005 | parse | Composition syntax (subLayers, references, variantSet ...) is not supported in this version. | [`tests/errors/P005.usda`](../tests/errors/P005.usda) |
| E101 | sema | Unknown prim type (only Xform, Scope, Mesh, Cube, Sphere). | [`tests/errors/E101.usda`](../tests/errors/E101.usda) |
| E102 | sema | Type mismatch: the value does not fit the declared type, or a schema attribute has the wrong type. | [`tests/errors/E102.usda`](../tests/errors/E102.usda) |
| E104 | sema | Two sibling prims with the same name under one parent. | [`tests/errors/E104.usda`](../tests/errors/E104.usda) |
| E105 | sema | A datacenter value out of range (slot must be >= 1, draw must not be negative ...). | [`tests/errors/E105.usda`](../tests/errors/E105.usda) |
| E106 | sema | Call to a function that does not exist. | [`tests/errors/E106.usda`](../tests/errors/E106.usda) |
| E107 | sema | `def` without a prim type. | [`tests/errors/E107.usda`](../tests/errors/E107.usda) |
| E108 | sema | Unknown value type name. | [`tests/errors/E108.usda`](../tests/errors/E108.usda) |
| E109 | sema | The same attribute is declared twice in one prim. | [`tests/errors/E109.usda`](../tests/errors/E109.usda) |
| E110 | sema | A built-in function is called with the wrong number of arguments. | [`tests/errors/E110.usda`](../tests/errors/E110.usda) |
| E111 | sema | A relationship target is not an absolute path (must start with `/`). | [`tests/errors/E111.usda`](../tests/errors/E111.usda) |
| E112 | sema | Unknown attribute name for this prim type (use `custom` for your own names), or a transform on a Scope. | [`tests/errors/E112.usda`](../tests/errors/E112.usda) |
| E113 | sema | A token value that is not allowed (visibility, purpose, status). | [`tests/errors/E113.usda`](../tests/errors/E113.usda) |
| E206 | sema | A relationship points to a prim that does not exist. | [`tests/errors/E206.usda`](../tests/errors/E206.usda) |
| E207 | sema | `xformOpOrder` names a transform op that is not defined on the prim. | [`tests/errors/E207.usda`](../tests/errors/E207.usda) |
| E208 | sema | Mesh: sum(faceVertexCounts) is not equal to len(faceVertexIndices). | [`tests/errors/E208.usda`](../tests/errors/E208.usda) |
| E209 | sema | Mesh: a face index is outside the points array. | [`tests/errors/E209.usda`](../tests/errors/E209.usda) |
| E301 | sema | Two machines in the same rack use overlapping slots. | [`tests/errors/E301.usda`](../tests/errors/E301.usda) |
| E302 | sema | A `check:` rule evaluates to false (for example rack power over its limit). | [`tests/errors/E302.usda`](../tests/errors/E302.usda) |
| E303 | sema | A machine sticks out of the top of its rack. | [`tests/errors/E303.usda`](../tests/errors/E303.usda) |
| E305 | sema | Jobs assigned to a machine need more CPU or memory than it has. | [`tests/errors/E305.usda`](../tests/errors/E305.usda) |
| E306 | sema | A job targets something that is not a machine. | [`tests/errors/E306.usda`](../tests/errors/E306.usda) |
| E307 | sema | A job is assigned to a machine whose status is "down". | [`tests/errors/E307.usda`](../tests/errors/E307.usda) |
| E401 | sema | Values that depend on each other in a cycle (a needs b, b needs a). | [`tests/errors/E401.usda`](../tests/errors/E401.usda) |
| E402 | sema | `usage()` points to a prim that does not exist. | [`tests/errors/E402.usda`](../tests/errors/E402.usda) |
| E403 | sema | A function argument refers to an attribute that does not exist, or has the wrong kind. | [`tests/errors/E403.usda`](../tests/errors/E403.usda) |
| E404 | sema | Values with different units are compared or added (W vs GB). | [`tests/errors/E404.usda`](../tests/errors/E404.usda) |
| E405 | sema | `usage()` names a snapshot file that cannot be opened. | [`tests/errors/E405.usda`](../tests/errors/E405.usda) |
| W202 | sema | Warning: `over` a prim that is not defined anywhere (legal USD, so only a warning). | [`tests/errors/W202.usda`](../tests/errors/W202.usda) |

# AI usage

> **Draft.** Parts marked ✏️ must be filled in by each member, in your own words, before the demo.

## 1. Tools and phases

| Tool | Used for |
|---|---|
| Claude (claude.ai, then Claude Code in VS Code) | Choosing the topic and the proposal; the Lark grammar (`grammar.lark`); the first version of every phase (lexer, parser with error recovery, semantic analysis, IR); test programs in `tests/`; `docs/errors.md` |
| ✏️ (other tools, if any) | ✏️ |

What we decided ourselves: the domain (datacenter configuration on top of USD), using Lark for the lexer and
parser, stopping at the IR, making the annotated AST our IR, dropping the general USD features (geometry,
transforms, arrays) so that the language is only about datacenters, and putting the phase name in every error
code (`LEX`, `SYN`, `SEM`). ✏️ add anything else you decided.

## 2. One example where the AI helped

**Error recovery in the parser.** Lark stops at the first syntax error. The AI suggested feeding tokens one by
one to Lark's *interactive parser*, so that on an error we can rewind the parser stack to a statement boundary
(a state that can accept `def`) and skip tokens until the next statement. This is `unwind()` and `sync()` in
`plenum/parser.py`. Because of it, `tests/cases/parse_error.usda` reports all four of its errors in one run instead of
stopping at the first one.

## 3. One example where the AI was wrong

**A test that only passed on the AI's machine.** `test_cli_build_writes_ir` read the compiler's output file with
`read_text()` and no encoding. The compiler writes UTF-8, but on our Windows machines (Korean locale) Python reads
files as cp949 by default, and our project path contains `문서`. The test failed with `UnicodeDecodeError`. We
found it on the first `pytest` run on our own computer and fixed it by passing `encoding="utf-8"`. Since then every
file the compiler and the tests open names its encoding.

**Cascading errors.** For two prims with the same name, the first version reported `SEM103` (duplicate prim) and then
`SEM104` (duplicate property) for every attribute inside the second prim, because both prims have the same path.
We saw it when running `tests/errors/SEM103.usda`. Now `check_prim()` in `plenum/semantic.py` reports `SEM103` and
skips the body of the duplicate.

✏️ Add one case that **you** found yourself while reading or running the code.

## 4. How we tested

- `tests/test_stages.py`: unit tests for each phase. Tokens with kind, text, line and column; the AST; every
  semantic check; name resolution (including names declared later and names inside variants); the IR annotations.
- `tests/test_cli.py`: runs the compiler exactly like `run.sh`. It compares the 12 demo programs in `tests/cases/`
  (easy / medium / error for each phase) with saved outputs in `tests/cases/expected/`. It checks exit codes
  (0 / 2, never 1), the one-line error format, empty / binary / deeply nested / random input, that every example in
  `examples/datacenter/` compiles, and that every code in `docs/errors.md` can happen and no other code exists.
- Generated vs. by hand: the AI generated the test programs. ✏️ Say what you checked or wrote yourselves (for
  example: we ran every case and read the output line by line; we added ...).

Run everything with `python -m pytest -q` (134 tests).

## 5. Two files we can explain line by line

| Member | File |
|---|---|
| ✏️ | `plenum/semantic.py` (the file that checks whether a name was declared: `resolve()`) |
| ✏️ | `plenum/parser.py` |

## Log

| Date | Tool | What | Why |
|---|---|---|---|
| 2026-11-11 | Claude | Compared MiniC and MiniUSD, looked for topics | First time with USD; to see the size of the project |
| 2026-11-12 | Claude | Made the datacenter topic concrete, wrote the proposal (Plenum) | Fit our ideas to the assignment |
| 2026-11-25 | Claude | First full compiler, examples, tests | To get the whole structure early and study it phase by phase |
| 2026-11-30 | Claude | Reduced the compiler to four phases (up to IR); rebuilt the lexer and parser on Lark | Our goal is the IR; Lark keeps the grammar in one file |
| 2026-12-02 | Claude Code | Matched the demo checklist (`run.sh`, exit codes, `errors.md`, test cases); annotated AST as the IR; datacenter-only schema; phase prefixes in error codes | Demo requirements |

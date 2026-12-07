# Plenum

**An OpenUSD-based functional configuration language for datacenters, inspired by HCL.**

You describe datacenters, rooms, racks, servers and jobs in a `.usda`-style file. Values such as the power a rack
uses are written as pure functions (`sum`, `fits`, ...). The compiler reads one file, checks it against a
datacenter schema, and produces an IR: the AST annotated with full paths, resolved names and types.

```usda
def Rack "A1"
{
    double powerLimit = 3000
    double used = sum(children.draw)             # power of all servers in this rack
    bool check:power = fits(used, powerLimit)    # a rule: used <= powerLimit

    def Server "com5"
    {
        int slot = 1
        double draw = 400
    }
}
```

## Run

Python 3.10+ and [Lark](https://github.com/lark-parser/lark). Install once, **before** the demo:

```bash
pip install -r requirements.txt     # lark, pytest
```

Every phase uses the same command:

```bash
./run.sh --phase lex   FILE     # tokens: line:col, kind, text
./run.sh --phase parse FILE     # parse tree (Lark)
./run.sh --phase sema  FILE     # symbol table (after every semantic check passes)
./run.sh --phase ir    FILE     # IR: annotated AST
```

Exit code: **0** valid program (only the result is printed) · **2** invalid program (one line per error,
`file:line:col: error[CODE]: message`) · **1** compiler bug (should never happen; `tests/test_cli.py` feeds empty,
binary, deeply nested and random files to every phase).

Error codes start with the phase that found them: `FIL` (reading the file), `LEX`, `SYN`, `SEM`.
The full list is in [`docs/errors.md`](docs/errors.md).

> **Windows:** run `./run.sh` from **Git Bash**. `run.sh` finds a real Python even when `python` is the
> Microsoft Store placeholder. Without Git Bash: `py -m plenum --phase ir FILE`.

## Demo programs

`tests/cases/` has three programs for each phase. Their expected output is in `tests/cases/expected/`.

| Phase | Easy | Medium | Error |
|---|---|---|---|
| lex | `lex_easy.usda` | `lex_medium.usda` (every token kind) | `lex_error.usda` (`$`, open string) |
| parse | `parse_easy.usda` | `parse_medium.usda` (5 levels of nesting, call inside a call) | `parse_error.usda` (recovers, 4 errors in one run) |
| sema | `sema_easy.usda` | `sema_medium.usda` (variants, rel, names declared later, `over`) | `sema_error.usda` (5 different errors) |
| ir | `ir_easy.usda` | `ir_medium.usda` (references, variants, nested call, external name) | `ir_error.usda` (wrong arguments, undefined name) |

A larger example is `examples/datacenter/`: one layer per team (facility, ops, jobs, monitoring snapshot), a rack
class and a server class with `cpu` / `gpu` variants. `dc.usda` stacks the layers with `subLayers`.

## What the IR does that the tree does not

`--phase parse` prints the parse tree: the grammar rules exactly as written. `--phase ir` prints the AST after
semantic analysis has filled in what it found (`plenum/ir.py`):

```
5:5         Attr /A1.check:power : bool = fits(/A1.used:double, /A1.powerLimit:double):bool   # ir_easy.usda
```

- **Names are resolved.** In the tree, `used` is just text. In the IR it is `/A1.used:double`: the declaration it
  refers to, with its type. An undeclared name is an error (`SEM105`).
- **`children` is resolved.** `children.draw` becomes `/A1/*.draw`: the children of that prim.
- **Types are attached.** Every call has its result type (`sum(...):double`), and an `int` written where a
  `double` is expected is converted: `double powerLimit = 3000` becomes `3000.0 (int -> double)`.
- **Full paths.** Every prim and attribute has its full path (`/DC/Room1/A1.used`), and attributes inside a
  variant get the variant in their path (`/Server{spec=gpu}.draw`).
- **Syntax is gone.** No braces or commas, and metadata (`references = ...`, `variants = ...`) is turned into
  `ref` and `select variant` lines.

## Compiler phases

| # | File | Phase |
|---|---|---|
| | `plenum/grammar.lark`, `plenum/grammar.py` | the grammar (tokens and rules), built into one Lark LALR(1) parser |
| 1 | `plenum/lexer.py` | characters → tokens; `LEX` errors; never stops early |
| 2 | `plenum/parser.py`, `plenum/ast_builder.py`, `plenum/ast_nodes.py` | tokens → parse tree (with panic-mode and phrase-level recovery) → AST |
| 3 | `plenum/semantic.py` | symbol table over paths; datacenter schema; names; types; built-in functions |
| 4 | `plenum/ir.py` | prints the annotated AST |
| | `plenum/compiler.py`, `plenum/__main__.py`, `run.sh` | runs the phases in order and stops after a phase with errors |

## Documents

- [`docs/errors.md`](docs/errors.md): every error code, with a program in `tests/errors/` that makes it happen
- [`docs/grammar.md`](docs/grammar.md): the grammar, tokens, prim types and schema, built-in functions
- [`docs/AI_USAGE.md`](docs/AI_USAGE.md): how we used AI

## Tests

```bash
python -m pytest -q          # 134 tests
ruff check plenum tests      # lint (config in ruff.toml)
```

## Known limitations

- **One file at a time.** `subLayers` and `references` are parsed and shown in the IR, but the files they point to
  are not read. Combining layers (USD composition) is out of scope. Because of that, a name in an `over` prim or a
  prim with `references` that is not declared in this file is marked `external` instead of being an error.
- The compiler does not compute function values. `check:` rules are type-checked only. Datacenter rules
  (`SEM501`–`SEM503`: overlapping slots, a server taller than its rack, a job that targets something other than a
  server) use only numbers written in the file, and skip values they cannot know.
- An empty file is valid for `--phase lex` (it has no tokens, only `EOF`). From `--phase parse` on, it is `SYN003`.

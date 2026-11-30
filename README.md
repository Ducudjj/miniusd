# Plenum

**An OpenUSD-based functional configuration language for datacenters, inspired by HCL.**

You describe racks, servers and job assignments in a miniUSD file. Values such as the power a rack uses
are written as pure functions (`sum`, `fits`, ...). The compiler checks the file, computes every value,
finds datacenter problems (overlapping slots, power over the limit, overloaded servers), and lowers it to an
IR where all functions are already computed.

```usda
def Xform "A1"                                   # a rack
{
    int totalU = 42
    double powerLimit = 3000
    double used = sum(children.draw)             # computed by the compiler
    bool check:power = fits(used, powerLimit)    # a rule: used <= powerLimit

    def Xform "com5"                             # a server in slot 1
    {
        int slot = 1
        double draw = 400
    }
}
```

## Run

Every phase uses the same command. Python 3.10+ only, nothing to install.

```bash
./run.sh --phase lex   FILE     # tokens: line:col, kind, text
./run.sh --phase parse FILE     # AST
./run.sh --phase sema  FILE     # symbol table (after all semantic and datacenter checks pass)
./run.sh --phase ir    FILE     # IR: flat record list after two optimization passes
```

Exit code: **0** valid program · **2** invalid program (one line per error, `file:line:col: error[CODE]: message`) ·
**1** compiler bug (should never happen; `tests/test_cli.py` feeds empty, binary and random files to every phase).

Extra phases: `usda` (back end 1: plain `.usda` with every function computed), `obj` (back end 2: 3D model),
`report` (rack summary), `plan BASE CHANGED` (what changes and which new errors appear).
Options: `--explain` (show the cause of each error, and the optimization log in `ir`), `-O0` (turn off pass 2).

> **Windows:** run `./run.sh` from **Git Bash**. `run.sh` finds a real Python even when `python` is the
> Microsoft Store placeholder. Without Git Bash: `py -m plenum --phase ir FILE`.

## Demo programs

`tests/cases/` has three programs for each phase (easy, medium, error). The expected output of each one
is in `tests/cases/expected/`.

| Phase | Easy | Medium | Error |
|---|---|---|---|
| lex | `lex_easy.usda` | `lex_medium.usda` (every token kind) | `lex_error.usda` (`$`, open string) |
| parse | `parse_easy.usda` | `parse_medium.usda` (5 levels of nesting, call inside call) | `parse_error.usda` (recovers and goes on) |
| sema | `sema_easy.usda` | `sema_medium.usda` (rel, xformOpOrder, Mesh) | `sema_error.usda` (5 different errors) |
| ir | `ir_easy.usda` | `ir_medium.usda` (both passes do work) | `ir_error.usda` (power and slot violations) |

A full example is `examples/datacenter/dc.usda` (2 racks, 4 servers, cable tray, jobs, a monitor that reads
`snapshot.usda`). `whatif.usda` is the same with one server changed to a GPU model:

```bash
./run.sh --phase plan examples/datacenter/dc.usda examples/datacenter/whatif.usda
```

## What the IR does that the tree does not

The IR (`plenum/records.py`, `plenum/optimize.py`) is a flat list of records with full paths, in output order.
- **Pass 1, constant folding:** every function call is replaced by its value.
  `double used = sum(children.draw)` becomes `ATTR /A1.used double 1900   # folded: sum(children.draw)`.
  This is safe because every built-in function is pure.
- **Pass 2, dead record elimination:** records that cannot change the result are deleted: a transform that is
  not listed in `xformOpOrder` (USD never applies it), a value equal to its fallback (`visibility = "inherited"`),
  and an empty `over`. Run `./run.sh --phase ir tests/cases/ir_medium.usda --explain` to see the log.

## Compiler phases

| # | File | Phase |
|---|---|---|
| 1 | `plenum/lexer.py` | characters → tokens (kind, text, line, column) |
| 2 | `plenum/parser.py`, `plenum/ast_nodes.py` | tokens → AST (recursive descent, panic-mode and phrase-level recovery) |
| 3 | `plenum/semantic.py` | symbol table over paths; types, schema, names, rel targets, xformOpOrder, Mesh |
| 4 | `plenum/scene.py` | AST → tree indexed by path |
| 5 | `plenum/evaluate.py` | evaluates the pure functions (dependency order, cycles, units, snapshot files) |
| 6 | `plenum/validate.py` | datacenter rules: slots, rack height, `check:` rules, job load |
| 7 | `plenum/records.py` | tree → flat record list (IR) |
| 8 | `plenum/optimize.py` | constant folding, dead record elimination |
| 9 | `plenum/backends/` | `.usda` and `.obj` back ends |
| | `plenum/compiler.py`, `plenum/__main__.py` | runs the phases in order, stops after a phase with errors |

## Documents

- `docs/errors.md`: every error code, with a program in `tests/errors/` that makes it happen
- `docs/grammar.md`: the grammar (EBNF), tokens, types and built-in functions
- `docs/AI_USAGE.md`: how we used AI

## Tests

```bash
python -m pytest -q          # 148 tests
ruff check plenum tests      # lint (config in ruff.toml)
```

## Known limitations

- **No composition** (subLayers, references, variantSet). The professor said it is optional, so `main` compiles
  one file. Using that syntax gives a clear error (`P005`). A version with composition is kept on the
  `feature/composition` branch.
- Without composition, each server's spec is written out in full (no reusable server class).
- The `.obj` back end uses translate and scale, not rotation.
- No spatial check between racks and Mesh equipment (the cable tray).

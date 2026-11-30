# AI usage

> **Draft.** Parts marked ✏️ must be filled in by each member, in your own words, before the demo.

## 1. Tools and phases

| Tool | Used for |
|---|---|
| Claude (claude.ai) | Choosing the topic and writing the proposal; first version of every phase (lexer, parser, semantic analysis, scene, evaluation, IR and optimization passes, `.usda` / `.obj` back ends); test programs; `docs/errors.md` |
| ✏️ (other tools, if any) | ✏️ |

What we did ourselves: chose the domain (datacenter configuration) and the HCL-inspired functional features, decided to drop composition after the professor said it was optional, ran and read every phase on our own machines, and checked each test case by reading its output.

## 2. One example where the AI helped

**Making every error code reachable.** We asked for a check that `docs/errors.md` matches the code. The AI wrote one tiny program per code in `tests/errors/` and a test (`tests/test_cli.py`) that runs each program and checks that its code really appears. It also checks the reverse: every code that appears in the source must be listed. On its first run, this test found a code (`W201`) that existed only in an old comment from the composition version. Without the test we would have kept a stale code in the documentation.

## 3. One example where the AI was wrong

**The compiler crashed on bad files.** The first version printed a Python traceback (exit code 1) when given a file that is not UTF-8 text or that does not exist, and it accepted an empty file with exit code 0. We found this by running the checks from the demo checklist (`./run.sh --phase ir garbage.src`, `empty.src`). The fix is `read_source()` in `plenum/compiler.py`: these cases now give `F001`, `F002` or `P003` and exit with 2. `tests/test_cli.py` now tries empty, binary and random files on every phase.

**A lexer bug at the end of a file.** In `read_number()` (`plenum/lexer.py`), the check for the exponent `e` was `self.peek() in "eE"`. At the end of the file `peek()` returns `""`, and in Python `"" in "eE"` is `True`, so a number at the very end of a file was read wrongly. A failing test showed this. We fixed it by comparing with a tuple, `("e", "E")`. The comment above that line explains why.

✏️ Add one case that **you** found yourself while reading or running the code.

## 4. How we tested

- `tests/test_stages.py`: unit tests for each phase (tokens, AST, every semantic check, evaluation, validation, both optimization passes, both back ends).
- `tests/test_cli.py`: runs the compiler exactly like `run.sh`. It compares the 12 demo programs in `tests/cases/` (easy / medium / error for each phase) with saved outputs in `tests/cases/expected/`, checks exit codes (0 / 2, never 1), the one-line error format, empty / binary / deeply nested / random input, and that every code in `docs/errors.md` can happen.
- Generated vs. by hand: the test programs were generated with the AI. ✏️ Describe what you checked or wrote yourselves (for example: we ran every case and read the output; we added …).

Run everything with `python -m pytest -q` (148 tests).

## 5. Two files we can explain line by line

| Member | File |
|---|---|
| ✏️ | `plenum/lexer.py` |
| ✏️ | `plenum/parser.py` |

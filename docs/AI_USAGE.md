# AI usage

> **Draft.** Parts marked ✏️ must be filled in by each member, in your own words, before the demo.
>
> How this file is put together: each member first writes their own notes under
> [Per-member notes](#per-member-notes) (with Claude's help, then checked by the member). Sections 1–5 are the
> combined summary for the whole team, rewritten from both members' notes once they are done.

## 1. Tools and phases

| Tool | Used for |
|---|---|
| Claude (claude.ai, then Claude Code in VS Code) | Choosing the topic and the proposal; the first version of every phase (lexer, parser with error recovery, semantic analysis, IR); rewriting the lexer and parser by hand (no Lark); test programs in `tests/`; `docs/errors.md` |
| ✏️ (other tools, if any) | ✏️ |

What we decided ourselves: the domain (datacenter configuration on top of USD), writing the lexer and parser by
hand instead of using Lark (so nothing has to be installed and we can explain every line), stopping at the IR, making the annotated AST our IR, dropping the general USD features (geometry,
transforms, arrays) so that the language is only about datacenters, and putting the phase name in every error
code (`LEX`, `SYN`, `SEM`). ✏️ add anything else you decided.

## 2. One example where the AI helped

**Error recovery in the parser.** A parser that stops at the first syntax error shows only one mistake per run.
The AI suggested panic-mode recovery: when one statement is wrong, `fail()` throws a `ParseError`, the nearest
list of items (the top of the file or a `{ }` body, `items()` in `plenum/parser.py`) catches it, drops the
half-read statement, and `sync()` skips tokens until the next statement. A missing `}` at the end of the file is
reported once per open block (`unclosed()`). Because of it, `tests/cases/parse_error.usda` reports all four of its
errors in one run instead of stopping at the first one.

## 3. One example where the AI was wrong

**A test that only passed on the AI's machine.** In an earlier version, which had a `build` command that wrote the
IR to a file (that command is gone now), the test `test_cli_build_writes_ir` read the compiler's output file with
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

Run everything with `python -m pytest -q` (167 tests; on our Windows machines `py -m pytest -q`).

## 5. Two files we can explain line by line

| Member | File |
|---|---|
| ✏️ | `plenum/semantic.py` (the file that checks whether a name was declared: `resolve()`) |
| ✏️ | `plenum/parser.py` |

## Per-member notes

### Member 1: 채성빈 (GitHub `alreadyburnnt`)

**Tools.** Claude Code in VS Code, working on a local clone of the `ir-only` branch (from 2026-12-02).
Work before that, and commits made by Claude without a member's name, are listed under "Claude" in the [Log](#log).

**What I used it for, and what I decided myself**

| Date | What Claude did | What I decided or checked |
|---|---|---|
| 12-02 | Matched the repo to the demo checklist: `run.sh` with `--phase`, exit codes 0 / 2 / 1, `docs/errors.md`, three test cases per phase (commit `466bc5b`) | IR = annotated AST (the checklist allows it). Make the language datacenter-only and drop general USD features. Put the phase in every error code (`FIL`, `LEX`, `SYN`, `SEM`) |
| 12-02 | Wrote `CLAUDE.md`: the design, the local environment (`py` instead of `python`, Git Bash, UTF-8 everywhere) and open items, so that every new session starts from the same context (`64db94e`) | What to keep in it |
| 12-03 | Read the `main` and `simple` branches in full and compared them with `ir-only` (size, parser, types, IR, error codes) (`de87a9c`) | Which branch to submit (the decision stays with us) |
| 12-08 | Fixed `custom rel` (`8b5bd2c`), see "Where the AI was wrong" below | Keep an empty file valid for `--phase lex` and an error (`SYN003`) from `--phase parse` on |
| 12-08 | Added static datacenter rules in `plenum/rules.py`: `SEM501` overlapping slots, `SEM502` server taller than its rack, `SEM503` job that targets something that is not a server (`56f039f`) | No function evaluation, only rules that need no computing. Only values written in the file count, and unknown values are skipped, so the compiler reports only what is surely wrong. No "target does not exist" check, because a target in another file is normal (`jobs.usda` → `ops.usda`) |
| 12-08 | Checked the repo against the demo checklist item by item, fed 69 strange files to every phase (empty, binary, NUL bytes, bad UTF-8, 5,000-deep nesting, random tokens), updated stale docs and rebuilt the language textbook | Read the report and chose what to fix |

**One example where the AI helped.** Before the demo, Claude ran every phase on empty, binary, unclosed and very
deeply nested files and on random token sequences, and checked that the exit code is always 0 or 2, never 1, and that
every error is one line in the `file:line:col: error[CODE]: message` format. After the lexer and parser were rewritten
by hand (`9f17201`), I asked for the same check again, and the new parser passed it too.

**Where the AI was wrong**

1. **`custom rel` was refused.** The AI-written `ast_builder.py` dropped the word `custom` when it came before
   `rel`, so a user-defined relationship such as `custom rel backup = </A2>` was reported as `SEM106` (unknown
   attribute name), even though `custom int ...` worked. Fixed in `8b5bd2c`; the test
   `test_custom_relationship_is_allowed` keeps it fixed. I did not find this one myself: Claude pointed it out
to me, so the AI found a mistake in code that an AI had written.
2. **Its own check was wrong.** When Claude checked the exit codes of the 12 demo programs, its first shell loop
   printed `exit=0` for the error programs too. The programs were printing errors, so the result could not be right.
   The cause was the loop, not the compiler: `$?` was read after another command had already run. Run again
   correctly, the error programs exit with 2. Lesson: an AI's check also needs checking.
3. **Stale documents.** After the code changed (new rules, Lark removed), the AI-written README, this file and
   the textbook still said "134 tests" and "Lark is required". The checklist review found it, and they were fixed
   on 12-08.

**How I tested.** `py -m pytest -q` (167 tests) and `ruff` after every change. I ran the demo programs in
`tests/cases/` with `./run.sh` in Git Bash and checked `echo $?`. What I checked myself in the console: that the
programs compile normally, and what the output of each phase looks like.

**Files I can explain line by line.** ✏️ (for example `plenum/rules.py`, `plenum/semantic.py`)

### Member 2: Daehyun Yoon (GitHub `Ducudjj`)

**Tools.** Claude (claude.ai, one long chat that could run code, read files and push to GitHub), from the topic
choice in November to 12-08. Commits that Claude made from that chat are listed under "Plenum Team" or "Claude"
in the [Log](#log); the parser rewrite `9f17201` is under my name.

**What I used it for, and what I decided myself**

| Date | What Claude did | What I decided or checked |
|---|---|---|
| before 11-26 | Compared topic ideas with me (a furniture showroom configurator, a drone idea from another team, my teammate's datacenter idea) and explained what HCL is; helped write the proposal (description, phases, input tests) | The topic: my teammate's datacenter idea on top of USD, with HCL only as a reference for the style |
| 11-26 | Wrote the first compiler and created the GitHub repository (`5fbfe98`) | The professor said composition was too much for us, so I asked to take it out of `main` and keep it on its own branch, `feature/composition` (`660a0f6`) |
| 11-26 – 11-29 | Explained the code to me phase by phase (AST, lexer, `KEYWORDS`/`PUNCT`, parser, `diagnostics.py`) with small exercises, and helped me get Python running on Windows (`py` instead of the Store `python`) | I ran the examples on my own PC and asked until I could follow each step |
| 11-30 | Matched the code to the demo checklist and the grading sheet (`8e7e65b`); then made the `simple` branch (`9d6d973`) and a PDF that explains every file for a beginner | Remove every bonus feature, stop at the IR, keep the code as small as possible |
| 12-07 | Looked for dead code on `simple` with a line tracker and probe programs, removed it, and made one demo program show every datacenter rule (`e0fd6ce`, `b8490fb`) | What counts as dead for us: also features that no demo program uses and that the slides do not ask for |
| 12-08 | Checked `ir-only` against only the checklist and the grading sheet, ran it on strange inputs, and compared hand-written and Lark parsers | Switch to a hand-written lexer and parser, because Lark has to be installed (checklist 6-7, and the grader may run our code on their own machine) and because a hand-written parser is easier to explain line by line. I explained this to my teammate, and we agreed |
| 12-08 | Rewrote `lexer.py` and `parser.py` by hand, compared every output with the Lark version, and removed the dead code that was left (`9f17201`) | Read the comparison results and asked for one more full dead-code check before pushing |

**One example where the AI helped.** To make sure the hand-written parser behaves like the Lark one, Claude ran
both on more than 3,000 programs (our tests, the examples, and randomly broken copies of them) and compared exit
codes, output and errors. Everything matched except some error wording. It also found that the Lark version took
more than 20 seconds on a 5,000-deep file with no closing braces; the new parser reports `SYN004` at once.

**Where the AI was wrong**

1. **It deleted code that was in use.** While removing dead code on `simple`, Claude removed the branch in
   `ir.py` that drops an `xformOp` not listed in `xformOpOrder`, because a coverage run seemed to say it never ran.
   The golden test for `ir_medium` failed right away: that demo program uses exactly this optimization. The
   line that really never ran was the one next to it. Claude put `ir.py` back. Lesson: dead code is decided by
   the tests, not by one coverage report read in a hurry.
2. **It argued from the slides without knowing what the professor had said.** When I asked whether function
   evaluation belongs after the IR, Claude said constant folding is an IR optimization and that the slides ask for
   "two optimization passes". My teammate then showed me that the professor had told us constant folding is not
   covered in this course. I brought that back, and Claude agreed that the professor's words come before a
   general milestone on a slide. We kept function evaluation out.
3. **The same shell mistake as my teammate's.** When Claude checked exit codes, a loop printed `0` for broken
   files because `$?` was read after `$(basename ...)` had already run. The error messages on the screen did not
   match the exit codes, and running it again correctly gave `2`.

**How I tested.** Most runs happened inside the Claude chat: I asked for them and read the results there.
- Generated by Claude: `pytest` and `ruff` after every change; the 12 demo programs with all four phases and their
  exit codes; strange files (empty, binary, huge numbers, 5,000-deep nesting); thousands of randomly broken copies
  of our test programs to look for crashes; the comparison of the hand-written parser with the Lark one; a line
  tracker that lists every line no test ever runs.
- Decided or checked by me: which inputs to try (for example, USD features we do not support must still give an
  error, not pass silently), and reading the outputs and exit codes to see that they made sense. On my own PC I
  ran the example programs while learning the code (11-26 – 11-29).

**Files I can explain line by line.** `plenum/lexer.py` (looks at the first character to decide the kind of token,
then reads to its end; `LEX` errors never stop it) and `plenum/parser.py` (one function per grammar rule; panic-mode
recovery in `items()` / `sync()` and the missing-`}` recovery in `unclosed()`). I chose these two because I asked for
the hand-written lexer and parser.

## Log

| Date | Tool | What | Why |
|---|---|---|---|
| 2026-11-11 | Claude | Compared MiniC and MiniUSD, looked for topics | First time with USD; to see the size of the project |
| 2026-11-12 | Claude | Made the datacenter topic concrete, wrote the proposal (Plenum) | Fit our ideas to the assignment |
| 2026-11-25 | Claude | First full compiler, examples, tests | To get the whole structure early and study it phase by phase |
| 2026-11-30 | Claude | Reduced the compiler to four phases (up to IR); rebuilt the lexer and parser on Lark | Our goal is the IR; Lark keeps the grammar in one file |
| 2026-12-02 | Claude Code | Matched the demo checklist (`run.sh`, exit codes, `errors.md`, test cases); annotated AST as the IR; datacenter-only schema; phase prefixes in error codes | Demo requirements |
| 2026-12-08 | Claude | Rewrote the lexer and recursive-descent parser by hand and removed Lark; checked that every output and exit code matches the Lark version on 3,000+ programs | Nothing to install for the demo or for the grader's machine; easier to explain line by line |

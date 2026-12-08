# AI usage

Team: 채성빈 (GitHub `alreadyburnnt`) and 윤대현 (GitHub `Ducudjj`).
Sections 1–5 are the summary for the whole team. Each member's own account is in
[Per-member notes](#per-member-notes), and every step is in the [Log](#log).

## At a glance

```mermaid
flowchart LR
    A["We decide<br/>topic · scope · IR · rules"] --> B["Claude writes<br/>code · tests · docs"]
    B --> C["Claude checks<br/>pytest · strange input"]
    C --> D["We run and read<br/>./run.sh · echo $?"]
    D -->|"wrong or unclear"| A
```

| | Claude | Us |
|---|---|---|
| **Tools** | claude.ai chat (윤대현) · Claude Code in VS Code (채성빈) | |
| **Decisions** | Suggests options | Choose: topic, scope, IR, datacenter rules, hand-written parser |
| **Code** | Writes every phase | Ask until we can explain each step |
| **Tests** | Generates test programs; runs 167 tests and 3,000+ comparisons | Choose inputs; run them in the console; read the output |
| **Mistakes** | Made 5 that we know of ([section 3](#3-one-example-where-the-ai-was-wrong)) | Caught through tests, reviews, the professor's words, and re-checking Claude's checks |

**In one line:** Claude writes and checks, and we decide and verify.

## 1. Tools and phases

We used only Claude, in two ways:

| Tool | Who | Used for |
|---|---|---|
| Claude on claude.ai (one long chat that could run code, read files and push to GitHub) | 윤대현, from the topic choice in November to 12-08 | Topic and proposal; the first compiler (all phases) and the GitHub repository; learning the code phase by phase; the `simple` branch; dead-code checks; rewriting the lexer and parser by hand |
| Claude Code in VS Code, on a local clone of `ir-only` | 채성빈, from 12-02 | Matching the repo to the demo checklist (`run.sh`, exit codes, `docs/errors.md`, test cases); `CLAUDE.md` as shared context; comparing the three branches; the `custom rel` fix; datacenter rules `SEM501`–`SEM503`; robustness checks before the demo; keeping the docs and the textbook up to date |

Claude commits without a member's name are listed as "Claude" in the [Log](#log).

By phase:

| Phase | File | How it was made |
|---|---|---|
| 1. lexer | `plenum/lexer.py` | First version by Claude (on Lark, 11-26); rewritten by hand on 12-08 at 윤대현's request |
| 2. parser | `plenum/parser.py`, `plenum/ast_builder.py` | Same as the lexer. `ast_builder.py` fixed for `custom rel` on 12-08 |
| 3. semantic | `plenum/semantic.py`, `plenum/rules.py` | `semantic.py` by Claude, reshaped on 12-02 (datacenter-only schema, `SEM` codes). `rules.py` added on 12-08 at 채성빈's request |
| 4. IR | `plenum/ir.py` | By Claude, after we chose the annotated AST as our IR (12-02) |
| tests and docs | `tests/`, `docs/` | Test programs and docs by Claude; what to test and the checking of results by us (section 4) |

**What we decided ourselves**

- **Topic**: a datacenter configuration language on top of USD (채성빈's idea), with HCL only as a style reference.
- **Scope**:
  - Composition (combining files) is out, because the professor said it was too much for us.
  - We stop at the IR.
  - Functions are not evaluated: the professor told us constant folding is not covered in this course.
  - Bonus features were removed.
- **Language**:
  - Datacenter-only: six prim types, no general USD geometry, transforms or arrays.
  - Every error code starts with its phase (`FIL`, `LEX`, `SYN`, `SEM`).
  - An empty file is valid for `--phase lex` and an error (`SYN003`) from `--phase parse` on.
- **IR**: the annotated AST. Names are resolved to their declarations, and every value gets its type and full path.
- **Datacenter rules**:
  - Only static rules that need no computing.
  - Only numbers written in the file count, and unknown values are skipped.
  - There is no "target does not exist" check, because a target in another file is normal.
- **Parser**: written by hand instead of with Lark. Nothing has to be installed on the grader's machine
  (checklist 6-7), and we can explain every line. 윤대현 proposed it, and we agreed together.

## 2. One example where the AI helped

**Checking that the hand-written parser behaves like the Lark one.** When we replaced Lark with a hand-written
lexer and parser on 12-08, Claude ran both versions on more than 3,000 programs and compared their exit codes,
output and errors. The programs were our tests, our examples, and randomly broken copies of them. Everything matched
except some error wording. The check also found that the Lark version took more than 20 seconds on a 5,000-deep file
with no closing braces; the new parser reports `SYN004` at once.

Afterwards, Claude also fed 69 strange files to every phase: empty, binary, NUL bytes, bad UTF-8, unclosed strings
and blocks, and random tokens. It checked that the exit code is always 0 or 2 and never 1, and that every error is
one line in the `file:line:col: error[CODE]: message` format.

## 3. One example where the AI was wrong

**It deleted code that was in use.** While removing dead code on the `simple` branch, Claude removed the branch in
`ir.py` that drops an `xformOp` not listed in `xformOpOrder`. One coverage run seemed to say that branch never ran.
The saved-output test for `ir_medium` failed right away, because that demo program uses exactly this optimization.
The line that really never ran was the one next to it. Claude put `ir.py` back.
**What we learned**: dead code is decided by the tests, not by one coverage report read in a hurry.

Other cases (details in the member notes):

- **A bug in AI-written code.** `ast_builder.py` dropped `custom` before `rel`, so `custom rel ...` was refused
  with `SEM106`. Claude found and fixed it (`8b5bd2c`), and a test keeps it fixed.
- **Arguing from the slides.** Claude said we should add constant folding because the slides ask for optimization
  passes. The professor had told us it is not covered in this course. We followed the professor and kept function
  evaluation out.
- **A wrong check.** When both of us asked for exit-code checks, Claude's shell loop printed `0` for broken files,
  because it read `$?` after another command had run. The error messages on the screen did not match the exit codes.
  Run again correctly, those files exit with `2`. An AI's check also needs checking.
- **Stale documents.** After the code changed (new rules, Lark removed), the README, this file and the textbook
  still said "134 tests" and "Lark is required". The checklist review found it, and we fixed them on 12-08.

## 4. How we tested

- `tests/test_stages.py`: unit tests for each phase. Tokens with kind, text, line and column; the AST; every
  semantic check; name resolution (including names declared later and names inside variants); the IR annotations.
- `tests/test_cli.py`: runs the compiler exactly like `run.sh`.
  - It compares the 12 demo programs in `tests/cases/` (easy / medium / error for each phase) with saved outputs in
    `tests/cases/expected/`.
  - It checks exit codes (0 / 2, never 1), the one-line error format, and empty / binary / deeply nested / random
    input.
  - It checks that every example in `examples/datacenter/` compiles, and that every code in `docs/errors.md` can
    happen and no other code exists.
- **Generated by Claude**:
  - the test programs and the unit tests;
  - `pytest` and `ruff` runs after every change;
  - strange and randomly broken input to look for crashes;
  - the comparison of the hand-written parser with the Lark one;
  - a line tracker that lists every line no test runs.
- **Done or decided by us**:
  - We chose which inputs to try. For example, USD features we do not support must still give an error, not pass
    silently.
  - We ran the programs in the Git Bash console with `./run.sh` and `echo $?`, to see that they compile normally
    and to see what each phase prints.
  - We read the outputs and exit codes to check that they make sense.

Run everything with `python -m pytest -q` (167 tests; on our Windows machines `py -m pytest -q`).

## 5. Two files we can explain line by line

| File | What to look at |
|---|---|
| `plenum/lexer.py` | Looks at the first character to decide the kind of token, then reads to its end. `LEX` errors never stop it |
| `plenum/parser.py` | One function per grammar rule. Panic-mode recovery in `items()` / `sync()`; a missing `}` is handled in `unclosed()` |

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

### Member 2: 윤대현 (GitHub `Ducudjj`)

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

"Claude" in the Who column means a Claude commit or step without a member's name.

| Date | Who | Tool | What | Commit |
|---|---|---|---|---|
| before 11-26 | 윤대현 | Claude | Compared topic ideas and MiniC / MiniUSD; made the datacenter topic concrete; wrote the proposal (Plenum) | |
| 11-26 | 윤대현 | Claude | First full compiler, examples and tests; created the GitHub repository | `5fbfe98` |
| 11-26 | 윤대현 | Claude | Took composition out of `main` and kept it on `feature/composition` (the professor said it was too much) | `660a0f6` |
| 11-26 | Claude | Claude | `ir-only`: reduced Plenum to a front end that stops at the IR; rebuilt the lexer and parser on Lark | `a42303e`, `ae3b601` |
| 11-26 – 11-29 | 윤대현 | Claude | Learned the code phase by phase with small exercises; got Python running on Windows | |
| 11-30 | 윤대현 | Claude | `main`: matched the demo checklist and the grading sheet; `simple` branch with no extras | `8e7e65b`, `9d6d973` |
| 12-02 | 채성빈 | Claude Code | `ir-only`: matched the demo checklist (`run.sh`, exit codes, `errors.md`, test cases); annotated AST as the IR; datacenter-only schema; phase prefixes in error codes | `466bc5b` |
| 12-03 | 채성빈 | Claude Code | `CLAUDE.md` with the environment and open items; compared `main`, `simple` and `ir-only` | `64db94e`, `de87a9c` |
| 12-07 | 윤대현 | Claude | `simple`: removed dead code; one demo program shows every datacenter rule | `e0fd6ce`, `b8490fb` |
| 12-08 | 채성빈 | Claude Code | Allowed `custom rel`; added static datacenter rules `SEM501`–`SEM503` | `8b5bd2c`, `56f039f` |
| 12-08 | 윤대현 | Claude | Rewrote the lexer and recursive-descent parser by hand and removed Lark; compared them with the Lark version on 3,000+ programs | `9f17201` |
| 12-08 | 채성빈 | Claude Code | Checked the repo against the demo checklist; robustness check on the new parser; updated stale docs; rebuilt the textbook | `50fb4ab` |
| 12-08 | both | Claude, Claude Code | Wrote the per-member notes and this summary | `d6da4cc` |

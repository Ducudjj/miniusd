"""run.sh 규칙 검사: 데모 체크리스트의 '4. How your program must run'.

  - 올바른 프로그램 → 종료 코드 0, 결과만 출력
  - 잘못된 프로그램 → 종료 코드 2, 오류 한 줄씩 (file:line:col: error[CODE]: message)
  - 컴파일러가 죽으면 → 1 (절대 나오면 안 됨)

tests/cases/<phase>_<easy|medium|error>.usda 의 출력은 tests/cases/expected/ 에 저장된 것과
똑같아야 한다. 출력을 일부러 바꿨다면: python tests/test_cli.py --update
"""
import os
import random
import re
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CASES = os.path.join(ROOT, "tests", "cases")
ERRORS = os.path.join(ROOT, "tests", "errors")
EXAMPLES = os.path.join(ROOT, "examples", "datacenter")
LINE = re.compile(r"^[^:\s]+:\d+:\d+: error\[(FIL|LEX|SYN|SEM)\d{3}\]: .+$")


def run(phase, path, cwd=CASES):
    p = subprocess.run([sys.executable, "-m", "plenum", "--phase", phase, path], cwd=cwd, check=False,
                       capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONPATH": ROOT})
    return p.returncode, p.stdout, p.stderr


def golden_text(name):
    code, out, err = run(name.split("_")[0], f"{name}.usda")
    return f"{out}--- stderr ---\n{err}--- exit {code} ---\n"


CASE_NAMES = sorted(f[:-5] for f in os.listdir(CASES) if f.endswith(".usda"))


def test_three_cases_per_phase():
    assert sorted(f"{p}_{k}" for p in ("lex", "parse", "sema", "ir")
                                for k in ("easy", "medium", "error")) == CASE_NAMES


@pytest.mark.parametrize("name", CASE_NAMES)
def test_case_output_matches_expected(name):
    with open(os.path.join(CASES, "expected", f"{name}.out"), encoding="utf-8") as f:
        assert golden_text(name) == f.read()


@pytest.mark.parametrize("name", CASE_NAMES)
def test_case_exit_code_and_error_format(name):
    code, out, err = run(name.split("_")[0], f"{name}.usda")
    if name.endswith("_error"):
        assert code == 2 and out == ""
        assert err and all(LINE.match(line) for line in err.splitlines()), err
    else:
        assert code == 0 and out and err == ""


@pytest.mark.parametrize("name", [*sorted(os.listdir(EXAMPLES)), "classes/rack.usda", "classes/server.usda"])
def test_examples_compile(name):
    if name.endswith(".usda"):
        assert run("ir", name, cwd=EXAMPLES)[0] == 0


@pytest.mark.parametrize("content", [b"", b"   \n\n", b"# only a comment\n", b"\x89PNG\r\n\x1a\n\x00\x00",
                                     b"\xff\xfe\xfd", b"}}}{{{", b"def", b'def Group "a" {' * 3000])
@pytest.mark.parametrize("phase", ["parse", "sema", "ir"])
def test_bad_input_never_crashes(tmp_path, content, phase):
    f = tmp_path / "bad.src"
    f.write_bytes(content)
    code, out, err = run(phase, str(f))
    assert code == 2 and out == "", err
    assert "Traceback" not in err and LINE.match(err.splitlines()[0])


def test_random_programs_never_crash(tmp_path):
    """무작위로 섞은 토큰으로 만든 프로그램 300개: 종료 코드는 0 또는 2뿐이어야 한다."""
    words = ['def', 'over', 'class', 'Rack', 'Server', 'Room', 'Group', 'Job', '"a"', '"b"', '{', '}', '(', ')',
             '[', ']', '=', ',', '.', ';', 'int', 'double', 'bool', 'rel', 'custom', 'x', 'slot', 'sum', 'fits',
             'usage', 'children', '1', '-2', '3.5', '</a>', '<a>', '@x@', '"s', '\n', ':', '$', 'variantSet',
             'variants', 'references', 'check:power', 'true']
    rng = random.Random(7)
    sys.path.insert(0, ROOT)
    from plenum.__main__ import main
    for i in range(300):
        f = tmp_path / f"r{i}.src"
        f.write_text(" ".join(rng.choice(words) for _ in range(rng.randint(0, 30))), encoding="utf-8")
        for phase in ("lex", "parse", "sema", "ir"):
            assert main(["--phase", phase, str(f)]) in (0, 2), f.read_text(encoding="utf-8")


# ---------------- docs/errors.md ----------------
def documented_codes():
    with open(os.path.join(ROOT, "docs", "errors.md"), encoding="utf-8") as f:
        return re.findall(r"^\| ((?:FIL|LEX|SYN|SEM)\d{3}) \|", f.read(), re.MULTILINE)


def test_every_code_in_source_is_documented():
    src = ""
    for name in os.listdir(os.path.join(ROOT, "plenum")):
        if name.endswith(".py"):
            with open(os.path.join(ROOT, "plenum", name), encoding="utf-8") as f:
                src += f.read()
    used = set(re.findall(r'"((?:FIL|LEX|SYN|SEM)\d{3})"', src))
    assert used == set(documented_codes())


@pytest.mark.parametrize("code", documented_codes())
def test_every_documented_code_can_happen(code):
    """tests/errors/<CODE>.usda 를 컴파일하면 그 코드가 나와야 한다 (FIL001은 없는 파일)."""
    exit_code, out, err = run("ir", f"{code}.usda", cwd=ERRORS)
    assert exit_code == 2 and out == ""
    assert f"error[{code}]" in err, err


if __name__ == "__main__" and "--update" in sys.argv:
    for n in CASE_NAMES:
        with open(os.path.join(CASES, "expected", f"{n}.out"), "w", encoding="utf-8", newline="\n") as f:
            f.write(golden_text(n))
    print(f"updated {len(CASE_NAMES)} expected outputs")


def test_compiler_needs_only_the_standard_library():
    """설치할 것이 없어야 한다 (체크리스트: 데모 중 설치 금지, 채점 PC에서 그대로 실행)."""
    import ast
    import glob
    files = glob.glob(os.path.join(ROOT, "plenum", "*.py"))
    assert files
    for path in files:
        with open(path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module]
            else:
                continue
            for n in names:
                assert n.split(".")[0] in sys.stdlib_module_names, f"{os.path.basename(path)} imports {n}"

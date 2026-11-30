"""run.sh 규칙 검사: 데모 체크리스트의 '4. How your program must run'.

  - 정상 프로그램 → 종료 코드 0, 결과 출력
  - 잘못된 프로그램 → 종료 코드 2, 한 줄짜리 오류 (file:line:col: error[CODE]: message)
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
LINE = re.compile(r"^[^:\s]+:\d+:\d+: (error|warning)\[[A-Z]\d{3}\]: .+$")


def run(phase, *files, cwd=CASES):
    p = subprocess.run([sys.executable, "-m", "plenum", "--phase", phase, *files], cwd=cwd, check=False,
                       capture_output=True, text=True, env={**os.environ, "PYTHONPATH": ROOT})
    return p.returncode, p.stdout, p.stderr


def golden_text(name):
    code, out, err = run(name.split("_")[0], f"{name}.usda")
    return f"{out}--- stderr ---\n{err}--- exit {code} ---\n"


CASE_NAMES = sorted(f[:-5] for f in os.listdir(CASES) if f.endswith(".usda"))


@pytest.mark.parametrize("name", CASE_NAMES)
def test_case_output_matches_expected(name):
    with open(os.path.join(CASES, "expected", f"{name}.out"), encoding="utf-8") as f:
        assert golden_text(name) == f.read()


@pytest.mark.parametrize("name", CASE_NAMES)
def test_case_exit_code_and_error_format(name):
    code, _, err = run(name.split("_")[0], f"{name}.usda")
    assert code == (2 if name.endswith("_error") else 0)
    for line in err.splitlines():
        assert LINE.match(line), line


@pytest.mark.parametrize("content", [b"", b"   \n\n", b"# only a comment\n", b"\x89PNG\r\n\x1a\n\x00\x00",
                                     b"\xff\xfe\xfd", b"}}}{{{", b"def", b'def Xform "a" {' * 2000])
@pytest.mark.parametrize("phase", ["parse", "sema", "ir"])
def test_bad_input_never_crashes(tmp_path, content, phase):
    f = tmp_path / "bad.src"
    f.write_bytes(content)
    code, _, err = run(phase, str(f))
    assert code == 2, err
    assert "Traceback" not in err and LINE.match(err.splitlines()[0])


def test_missing_file():
    code, _, err = run("ir", "no_such_file.src")
    assert code == 2 and "error[F001]" in err


def test_random_programs_never_crash(tmp_path):
    """무작위로 섞은 토큰 200개 프로그램: 종료 코드는 0 또는 2뿐이어야 한다."""
    words = ['def', 'over', 'Xform', 'Cube', 'Mesh', '"a"', '"b"', '{', '}', '(', ')', '[', ']', '=', ',', '.',
             'int', 'double', 'float3', 'rel', 'custom', 'x', 'slot', 'sum', 'fits', 'children', '1', '-2',
             '3.5', '</a>', '<a>', '@x@', '"s', '\n', ':', '$', 'variantSet', 'token[]', 'xformOpOrder']
    rng = random.Random(7)
    sys.path.insert(0, ROOT)
    from plenum.__main__ import main
    for i in range(200):
        f = tmp_path / f"r{i}.src"
        f.write_text(" ".join(rng.choice(words) for _ in range(rng.randint(0, 30))))
        for phase in ("lex", "parse", "sema", "ir", "usda", "obj"):
            assert main(["--phase", phase, str(f)]) in (0, 2), f.read_text()


# ---------------- docs/errors.md ----------------
def documented_codes():
    with open(os.path.join(ROOT, "docs", "errors.md"), encoding="utf-8") as f:
        return re.findall(r"^\| ([A-Z]\d{3}) \|", f.read(), re.MULTILINE)


def test_every_code_in_source_is_documented():
    src = ""
    for dirpath, _, files in os.walk(os.path.join(ROOT, "plenum")):
        for name in files:
            if name.endswith(".py"):
                with open(os.path.join(dirpath, name), encoding="utf-8") as f:
                    src += f.read()
    used = set(re.findall(r'"([FLPEW]\d{3})"', src))
    assert used == set(documented_codes())


@pytest.mark.parametrize("code", documented_codes())
def test_every_documented_code_can_happen(code):
    path = os.path.join(ERRORS, f"{code}.usda")
    if code == "F001":
        path = os.path.join(ERRORS, "does_not_exist.usda")
    exit_code, _, err = run("ir", path, cwd=ERRORS)
    assert f"[{code}]" in err
    assert exit_code == (0 if code.startswith("W") else 2)


if __name__ == "__main__" and "--update" in sys.argv:
    os.makedirs(os.path.join(CASES, "expected"), exist_ok=True)
    for n in CASE_NAMES:
        with open(os.path.join(CASES, "expected", f"{n}.out"), "w", encoding="utf-8") as f:
            f.write(golden_text(n))
    print(f"updated {len(CASE_NAMES)} expected outputs")

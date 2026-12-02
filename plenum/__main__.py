"""명령줄. 보통은 프로젝트 루트의 run.sh로 실행한다.

  ./run.sh --phase lex|parse|sema|ir FILE
  (run.sh 없이: python -m plenum --phase ir FILE)

종료 코드: 0 = 올바른 프로그램(결과 출력), 2 = 잘못된 프로그램(오류 출력), 1 = 컴파일러 자체의 버그.
"""
import argparse
import sys

from .compiler import PHASES, run


def main(argv=None) -> int:
    # 콘솔이 표현하지 못하는 글자가 있어도 죽지 않게 (Windows 한국어 콘솔 = cp949)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(prog="run.sh", description="Plenum compiler: a datacenter configuration language")
    ap.add_argument("--phase", required=True, choices=PHASES, help="stop after this phase and print its result")
    ap.add_argument("file")
    args = ap.parse_args(argv)
    try:
        out, diags = run(args.file, args.phase)
    except Exception as e:  # noqa: BLE001 - 여기까지 오면 컴파일러 버그다
        print(f"internal compiler error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    if diags.has_errors():
        print(diags.format(), file=sys.stderr)
        return 2
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())

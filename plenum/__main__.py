"""명령줄 입구. 수업 데모 체크리스트의 형식 그대로 쓴다 (run.sh가 이걸 부른다).

  ./run.sh --phase lex    FILE    토큰 (종류, 원래 글자, 줄, 칸)
  ./run.sh --phase parse  FILE    AST
  ./run.sh --phase sema   FILE    심볼 테이블 (의미 분석·계산·데이터센터 검증 통과 시)
  ./run.sh --phase ir     FILE    최적화된 레코드 리스트 (IR)
  ./run.sh --phase usda   FILE    백엔드 1: 순수 .usda
  ./run.sh --phase obj    FILE    백엔드 2: 3D 모델 .obj
  ./run.sh --phase report FILE    랙·서버 요약 보고서
  ./run.sh --phase plan   BASE CHANGED   what-if 비교

옵션: --explain  오류마다 원인 추적 줄을 덧붙이고, ir에서는 패스 로그도 출력
      -O0        죽은 레코드 제거(패스 2)를 끔

종료 코드: 0 = 정상 프로그램, 2 = 잘못된 프로그램(오류 출력), 1 = 컴파일러 자체 오류
결과는 stdout, 오류·경고는 stderr로 나간다.
"""
import argparse
import sys

from .ast_nodes import dump_ast
from .compiler import ORDER, compile_file, plan
from .optimize import format_pass_log
from .records import dump_records

PHASES = [*ORDER, "usda", "obj", "report", "plan"]


def render(c, phase, explain):
    if phase == "lex":
        rows = [f"{'LINE:COL':<10} {'KIND':<7} TEXT"]
        rows += [f"{t.loc.line}:{t.loc.col:<{9 - len(str(t.loc.line))}} {t.kind:<7} {t.text}" for t in c.tokens]
        return "\n".join(rows)
    if phase == "parse":
        return dump_ast(c.layer)
    if phase == "sema":
        return c.symbols.dump()
    if phase == "ir":
        text = dump_records(c.records)
        return text + ("\n\n" + format_pass_log(c.pass_log) if explain else "")
    if phase == "report":
        return c.report.rstrip("\n")
    return (c.flat if phase == "usda" else c.obj).rstrip("\n")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="plenum", description="Plenum: a miniUSD compiler for datacenters")
    ap.add_argument("--phase", required=True, choices=PHASES)
    ap.add_argument("files", nargs="+", metavar="FILE")
    ap.add_argument("--explain", action="store_true", help="show cause-tracing notes and the pass log")
    ap.add_argument("-O", dest="opt", type=int, default=1, choices=[0, 1], help="optimization level")
    args = ap.parse_args(argv)

    try:
        if args.phase == "plan":
            if len(args.files) != 2:
                ap.error("--phase plan needs two files: BASE CHANGED")
            print(plan(*args.files), end="")
            return 0
        if len(args.files) != 1:
            ap.error(f"--phase {args.phase} takes exactly one file")

        until = args.phase if args.phase in ORDER else ("sema" if args.phase == "report" else "ir")
        c = compile_file(args.files[0], until, args.opt)
        failed = c.diags.has_errors()
        if not failed or (args.phase == "report" and c.evaluator is not None):
            print(render(c, args.phase, args.explain))
        if c.diags.items:
            print(c.diags.format(args.explain), file=sys.stderr)
        return 2 if failed else 0
    except Exception as e:  # noqa: BLE001 -- 마지막 안전망: 컴파일러 버그도 traceback 대신 한 줄로 알리고 1
        print(f"{args.files[0]}: internal compiler error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

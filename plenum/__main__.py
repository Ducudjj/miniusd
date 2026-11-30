"""명령줄 입구. run.sh가 이걸 부른다.

  ./run.sh --phase lex   FILE    토큰 (줄:칸, 종류, 원래 글자)
  ./run.sh --phase parse FILE    AST
  ./run.sh --phase sema  FILE    심볼 테이블 (의미 분석·계산·데이터센터 검사를 통과하면)
  ./run.sh --phase ir    FILE    IR (최적화된 레코드 목록)

종료 코드: 0 = 정상 프로그램, 2 = 잘못된 프로그램, 1 = 컴파일러 자체 오류
결과는 stdout, 오류·경고는 stderr로 나간다.
"""
import argparse
import sys

from .ast_nodes import dump_ast
from .compiler import PHASES, compile_file
from .ir import dump_ir


def render(c, phase):
    if phase == "lex":
        rows = [f"{'LINE:COL':<10} {'KIND':<7} TEXT"]
        rows += [f"{f'{t.loc.line}:{t.loc.col}':<10} {t.kind:<7} {t.text}" for t in c.tokens]
        return "\n".join(rows)
    if phase == "parse":
        return dump_ast(c.layer)
    if phase == "sema":
        return c.symbols.dump()
    return dump_ir(c.ir)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="plenum", description="Plenum: a miniUSD compiler for datacenters")
    ap.add_argument("--phase", required=True, choices=PHASES)
    ap.add_argument("file")
    args = ap.parse_args(argv)
    try:
        c = compile_file(args.file, args.phase)
        if not c.diags.has_errors():
            print(render(c, args.phase))
        if c.diags.items:
            print(c.diags.format(), file=sys.stderr)
        return 2 if c.diags.has_errors() else 0
    except Exception as e:  # noqa: BLE001 -- 마지막 안전망: 컴파일러 버그도 traceback 대신 한 줄로 알리고 1
        print(f"{args.file}: internal compiler error: {type(e).__name__}: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

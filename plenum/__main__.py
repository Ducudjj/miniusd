"""명령줄 사용법 (프로젝트 루트에서 실행)

  python -m plenum build FILE.usda [-o OUT.ir]             # 1~4단계를 거쳐 IR을 출력
  python -m plenum emit tokens|tree|ast|symbols|ir FILE.usda   # 단계별 중간 결과
      tokens: 1  tree: 2 (Lark 파스 트리)  ast: 2  symbols: 3  ir: 4
"""
import argparse
import sys

from .ast_nodes import dump_ast
from .compiler import compile_file


def main(argv=None):
    ap = argparse.ArgumentParser(prog="plenum", description="Plenum: miniUSD compiler front end (up to IR)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="compile FILE into its IR record list")
    b.add_argument("file")
    b.add_argument("-o", "--output", help="write the IR to this file instead of stdout")
    e = sub.add_parser("emit", help="print the result of one compiler stage")
    e.add_argument("stage", choices=["tokens", "tree", "ast", "symbols", "ir"])
    e.add_argument("file")
    args = ap.parse_args(argv)

    r = compile_file(args.file)

    if args.cmd == "build":
        out = r.dump() + "\n"
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(out)
        else:
            print(out, end="")
    elif args.stage == "tokens":
        for t in r.tokens:
            print(f"{str(t.loc):<28} {t!r}")
    elif args.stage == "tree":
        print(r.tree.pretty(), end="")
    elif args.stage == "ast":
        print(dump_ast(r.layer))
    elif args.stage == "symbols":
        print(r.symbols.dump())
    else:
        print(r.dump())

    if r.diags.items:
        print("\n" + r.diags.format(), file=sys.stderr)
    return 1 if r.diags.has_errors() else 0


if __name__ == "__main__":
    sys.exit(main())

"""명령줄 사용법 (프로젝트 루트에서 실행)

  python -m plenum build ROOT.usda [-o OUT.usda] [--obj OUT.obj] [--report R.txt] [-O0|-O1]
  python -m plenum emit tokens|ast|symbols|ir FILE.usda   # 파일 하나: 1, 2, 3, 4단계 결과
  python -m plenum emit stage ROOT.usda                   # 5단계: 모든 opinion과 승자
  python -m plenum emit records ROOT.usda [-O0|-O1]       # 7.5~8단계: 레코드 리스트 + 패스 로그
  python -m plenum plan BASE.usda CHANGED.usda            # what-if 비교
  python -m plenum diff OURS.usda USDCAT.usda             # usdcat --flatten 결과와 비교
"""
import argparse
import sys

from .ast_nodes import dump_ast
from .compiler import build, plan
from .compose import Composer, dump_stage
from .diagnostics import Diagnostics
from .diff import diff_files
from .ir import dump_ir, lower
from .lexer import tokenize
from .parser import Parser
from .records import dump_records
from .semantic import check


def main(argv=None):
    ap = argparse.ArgumentParser(prog="plenum", description="Plenum: miniUSD compiler for datacenters")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="compile ROOT into a flattened .usda (+ .obj) and a report")
    b.add_argument("root")
    b.add_argument("-o", "--output")
    b.add_argument("--obj", help="also write the 3D model (.obj backend)")
    b.add_argument("--report")
    b.add_argument("-O", dest="opt", type=int, default=1, choices=[0, 1],
                   help="0: constant folding only (use this to diff against usdcat), 1: + dead record elimination")
    e = sub.add_parser("emit", help="print the result of one compiler stage")
    e.add_argument("stage", choices=["tokens", "ast", "symbols", "ir", "stage", "records"])
    e.add_argument("file")
    e.add_argument("-O", dest="opt", type=int, default=1, choices=[0, 1])
    p = sub.add_parser("plan", help="show what changes between two configurations")
    p.add_argument("base")
    p.add_argument("changed")
    d = sub.add_parser("diff", help="compare two flattened .usda files (e.g. ours vs usdcat --flatten)")
    d.add_argument("a")
    d.add_argument("b")
    args = ap.parse_args(argv)

    if args.cmd == "build":
        r = build(args.root, opt=args.opt)
        if r.diags.items:
            print(r.diags.format() + "\n", file=sys.stderr)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(r.flat)
        else:
            print(r.flat)
        if args.obj:
            with open(args.obj, "w", encoding="utf-8") as f:
                f.write(r.obj)
        if args.report:
            with open(args.report, "w", encoding="utf-8") as f:
                f.write(r.report)
        print(r.report)
        return 1 if r.diags.has_errors() else 0

    if args.cmd == "plan":
        print(plan(args.base, args.changed), end="")
        return 0

    if args.cmd == "diff":
        text, n = diff_files(args.a, args.b)
        print(text, end="")
        return 1 if n else 0

    diags = Diagnostics()
    if args.stage == "stage":
        c = Composer(args.file, diags)
        print(dump_stage(c.compose()))
    elif args.stage == "records":
        r = build(args.file, opt=args.opt)
        diags = r.diags
        print(dump_records(r.records))
        print("\n" + r.pass_report)
    else:
        with open(args.file, encoding="utf-8") as f:
            text = f.read()
        tokens = tokenize(text, args.file, diags)
        if args.stage == "tokens":
            for t in tokens:
                print(f"{str(t.loc):<28} {t!r}")
        else:
            layer = Parser(tokens, args.file, diags).parse_layer()
            symbols = check(layer, diags)
            if args.stage == "ast":
                print(dump_ast(layer))
            elif args.stage == "symbols":
                print(symbols.dump())
            else:
                print(dump_ir(lower(layer)))
    if diags.items:
        print("\n" + diags.format(), file=sys.stderr)
    return 1 if diags.has_errors() else 0


if __name__ == "__main__":
    sys.exit(main())

"""전체 파이프라인 드라이버. 각 단계는 별도 모듈이고, 여기서 순서대로 연결한다.

  1 lexer → 2 parser → 3 semantic(+심볼 테이블) → 4 scene(장면 트리)
  → 5 evaluate(함수 계산) → 6 validate(데이터센터 규칙)
  → 7 records(평탄화) → 8 optimize(패스 2개) → 9 backends(.usda, .obj) + report
"""
import os
from dataclasses import dataclass

from .backends.obj import emit_obj
from .backends.usda import emit_usda
from .diagnostics import Diagnostics
from .evaluate import Evaluator
from .optimize import format_pass_report, run_passes
from .parser import parse
from .records import flatten_stage
from .report import report
from .scene import Stage, build_scene
from .semantic import check
from .validate import validate


@dataclass
class Result:
    stage: Stage
    evaluator: Evaluator
    diags: Diagnostics
    records: list          # 최적화 후 레코드 리스트
    pass_report: str
    flat: str              # 백엔드 1: .usda
    obj: str               # 백엔드 2: .obj
    report: str


def build(path: str, opt: int = 1) -> Result:
    diags = Diagnostics()
    name = os.path.basename(path)
    with open(path, encoding="utf-8") as f:
        text = f.read()

    layer = parse(text, name, diags)                       # 1, 2
    check(layer, diags)                                    # 3
    stage = build_scene(layer, name)                       # 4
    ev = Evaluator(stage, diags, os.path.dirname(os.path.abspath(path))).run()   # 5
    validate(stage, ev, diags)                             # 6

    records = flatten_stage(stage)                         # 7
    records, passes, sizes = run_passes(records, ev, opt)  # 8
    flat = emit_usda(records, name, stage.default_prim)    # 9
    obj = emit_obj(records, name)
    return Result(stage, ev, diags, records, format_pass_report(passes, sizes), flat, obj,
                  report(stage, ev, diags))


def plan(base_path: str, changed_path: str) -> str:
    """what-if 분석: 두 파일을 각각 컴파일해서 무엇이 바뀌고 어떤 오류가 새로 생기는지 비교."""
    a, b = build(base_path), build(changed_path)
    out = [f"Plan: {a.stage.root_file} → {b.stage.root_file}", ""]
    changes = 0
    for path in b.stage.prims:
        pb = b.stage.prims[path]
        pa = a.stage.prims.get(path)
        if pa is None:
            out.append(f"+ {path}")
            changes += 1
            continue
        lines = []
        for name in pb.resolved:
            va, vb = a.evaluator.get(path, name), b.evaluator.get(path, name)
            ta = None if va is None else va.v
            tb = None if vb is None else vb.v
            if ta != tb:
                lines.append(f"    {name}: {_t(ta)} → {_t(tb)}   ({pb.resolved[name].source()})")
        if lines:
            out.append(f"~ {path}")
            out.extend(lines)
            changes += 1
    for path in a.stage.prims:
        if path not in b.stage.prims:
            out.append(f"- {path}")
            changes += 1
    if not changes:
        out.append("(no changes)")

    old = {(d.code, d.message) for d in a.diags.errors}
    new = [d for d in b.diags.errors if (d.code, d.message) not in old]
    out.append("")
    if new:
        out.append(f"✗ Applying this change introduces {len(new)} new error(s):")
        out.extend("  " + d.format().replace("\n", "\n  ") for d in new)
    else:
        out.append("✓ No new errors.")
    return "\n".join(out) + "\n"


def _t(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return "(none)" if v is None else str(v)

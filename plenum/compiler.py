"""전체 파이프라인 드라이버. 각 단계는 별도 모듈이고, 여기서 순서대로 연결한다.

  [lex]   1 lexer
  [parse] 2 parser
  [sema]  3 semantic(심볼 테이블) → 4 scene(장면 트리) → 5 evaluate(함수 계산) → 6 validate(데이터센터 규칙)
  [ir]    7 records(평탄화) → 8 optimize(패스 2개)
  [백엔드] 9 usda / obj, 그리고 report

어떤 단계에서 오류가 나오면 그 단계가 끝난 뒤 멈춘다. 예를 들어 문법 오류가 있는 파일로
의미 분석을 하면, 문법 오류 때문에 생긴 엉뚱한 의미 오류가 줄줄이 나오기 때문이다.

입력 파일 자체가 이상한 경우(없음, 텍스트가 아님, 비어 있음)도 오류 코드로 보고한다.
컴파일러가 파이썬 오류(traceback)를 내며 죽는 일은 없어야 한다.
"""
import os
from dataclasses import dataclass, field

from .backends.obj import emit_obj
from .backends.usda import emit_usda
from .diagnostics import Diagnostics, Loc
from .evaluate import Evaluator
from .lexer import tokenize
from .optimize import run_passes
from .parser import Parser
from .records import flatten_stage
from .report import report
from .scene import build_scene
from .semantic import check
from .validate import validate

ORDER = ["lex", "parse", "sema", "ir"]


@dataclass
class Compilation:
    """한 파일을 컴파일한 결과. 어느 단계까지 갔는지에 따라 뒤쪽 칸은 None일 수 있다."""
    name: str
    diags: Diagnostics = field(default_factory=Diagnostics)
    tokens: list = None
    layer: object = None        # AST
    symbols: object = None      # 심볼 테이블
    stage: object = None        # 장면 트리
    evaluator: object = None
    records: list = None        # 최적화 후 레코드 리스트 (= IR)
    pass_log: list = None

    @property
    def flat(self):
        return emit_usda(self.records, self.name, self.stage.default_prim)

    @property
    def obj(self):
        return emit_obj(self.records, self.name)

    @property
    def report(self):
        return report(self.stage, self.evaluator, self.diags)


def read_source(path, name, diags):
    """파일을 읽는다. 없거나 텍스트가 아니면 오류를 기록하고 None."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        diags.error("F001", f"cannot read file: {e.strerror or e}", Loc(name, 1, 1))
        return None
    try:
        text = data.decode("utf-8-sig")       # -sig: 메모장이 붙이는 BOM 제거
    except UnicodeDecodeError as e:
        diags.error("F002", f"not a text file (invalid UTF-8 byte at offset {e.start})", Loc(name, 1, 1))
        return None
    if "\x00" in text:
        diags.error("F002", "not a text file (contains NUL bytes)", Loc(name, 1, 1))
        return None
    return text


def compile_file(path, until="ir", opt=1) -> Compilation:
    c = Compilation(os.path.basename(path))
    d = c.diags
    text = read_source(path, c.name, d)
    if text is None:
        return c
    try:
        _run(c, text, path, until, opt)
    except RecursionError:
        # 괄호나 prim이 수천 단계로 중첩된 입력: 파이썬 재귀 한도를 넘음
        d.error("P004", "nesting is too deep", Loc(c.name, 1, 1))
    return c


def _run(c, text, path, until, opt):
    d = c.diags
    c.tokens = tokenize(text, c.name, d)                                  # 1
    if until == "lex":
        return
    c.layer = Parser(c.tokens, c.name, d).parse_layer()                   # 2
    if not c.layer.prims and not d.has_errors():
        d.error("P003", "empty program: expected at least one 'def'", c.tokens[-1].loc)
    if d.has_errors() or until == "parse":
        return
    c.symbols = check(c.layer, d)                                         # 3
    if d.has_errors():
        return
    c.stage = build_scene(c.layer, c.name)                                # 4
    c.evaluator = Evaluator(c.stage, d, os.path.dirname(os.path.abspath(path))).run()   # 5
    validate(c.stage, c.evaluator, d)                                     # 6
    if d.has_errors() or until == "sema":
        return
    records = flatten_stage(c.stage)                                      # 7
    c.records, c.pass_log = run_passes(records, c.evaluator, opt)         # 8


def plan(base_path: str, changed_path: str) -> str:
    """what-if 분석: 두 파일을 각각 컴파일해서 무엇이 바뀌고 어떤 오류가 새로 생기는지 비교."""
    a, b = compile_file(base_path, "sema"), compile_file(changed_path, "sema")
    if a.evaluator is None or b.evaluator is None:
        bad = a if a.evaluator is None else b
        return f"Plan: cannot compare, {bad.name} has errors before evaluation\n"
    out = [f"Plan: {a.name} → {b.name}", ""]
    changes = 0
    for path, pb in b.stage.prims.items():
        if path not in a.stage.prims:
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
        out.append(f"Applying this change introduces {len(new)} new error(s):")
        out.extend("  " + d.format() for d in new)
    else:
        out.append("No new errors.")
    return "\n".join(out) + "\n"


def _t(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    return "(none)" if v is None else str(v)

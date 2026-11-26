"""5단계: 함수 평가 (Evaluation)

장면 트리에서 함수 호출식을 실제 값으로 계산한다.
반드시 장면 트리를 다 만든 '다음'이어야 한다: sum(children.draw)는
자식 prim들이 모두 있어야 계산할 수 있기 때문이다.

함수형 특징:
  - 모든 내장함수는 순수 함수다. 같은 입력이면 항상 같은 결과.
  - 값은 한 번 계산되면 바뀌지 않는다 (메모이제이션 = 상수 접기).
  - 대입, 반복문, 값 변경이 없다. 의존 관계만 있다.

의존 관계 분석: used가 다른 속성을 쓰면 그것부터 계산한다(깊이 우선).
계산 중인 속성을 다시 만나면 순환(E401)이다.

단위: 속성의 customData unit(예: "W")을 따라가며, fits(W, GB)처럼 단위가
다른 값을 비교하면 E404 오류.

스냅샷 읽기: usage(@./snapshot.usda@, </Metrics/com6>, "cpuUsage")
  다른 .usda 파일(모니터링 도구가 내보낸 사용량)을 읽어서 값을 가져온다.
  같은 스냅샷 파일이면 항상 같은 값 → 순수 함수. 스냅샷이 바뀌면 다시 컴파일한다.
  (composition 버전에서는 스냅샷을 subLayer로 겹쳤다. 이 버전은 함수가 직접 읽는다.)
"""
import os

from dataclasses import dataclass, field

from .ast_nodes import Call, Literal, Member, Name, expr_to_str
from .diagnostics import Diagnostics
from .scene import Stage


@dataclass
class Value:
    v: object
    unit: str | None = None
    opinion: object = None                       # 이 값을 정한 opinion (출처 추적)
    trace: list = field(default_factory=list)    # sum 등의 기여 항목: [(경로, Value)]


@dataclass
class ListValue:
    items: list   # [(자식 경로, Value)]


def literal_to_py(lit: Literal):
    if lit.kind in ("tuple", "list"):
        return [literal_to_py(x) for x in lit.value]
    return lit.value


class Evaluator:
    def __init__(self, stage: Stage, diags: Diagnostics, base_dir: str = ".", base_display: str = "."):
        self.stage = stage
        self.diags = diags
        self.base_dir = base_dir           # 스냅샷 파일 경로의 기준 폴더
        self.base_display = base_display
        self.external = {}                 # 스냅샷 파일 절대경로 -> Evaluator (한 번만 읽음)
        self.memo: dict = {}
        self.stack: list = []      # 지금 계산 중인 (경로, 속성) - 순환 검사용
        self.failed: set = set()

    def run(self):
        for prim in self.stage.walk():
            for name in prim.resolved:
                self.get(prim.path, name)
        return self

    def get(self, path, name) -> Value | None:
        key = (path, name)
        if key in self.memo:
            return self.memo[key]
        if key in self.failed:
            return None
        prim = self.stage.prims.get(path)
        op = prim.resolved.get(name) if prim else None
        if op is None:
            return None
        if key in self.stack:
            cyc = self.stack[self.stack.index(key):] + [key]
            self.diags.error("E401", "circular dependency: " + " → ".join(n for _, n in cyc), op.loc)
            self.failed.update(cyc)
            return None
        unit = op.prop.custom_data.get("unit")
        expr = op.value
        if expr is None:
            return None
        if isinstance(expr, Literal):
            val = Value(literal_to_py(expr), unit, op)
        else:
            self.stack.append(key)
            try:
                val = self.eval_expr(expr, path)
            finally:
                self.stack.pop()
            if val is None:
                self.failed.add(key)
                return None
            if isinstance(val, ListValue):
                self.diags.error("E403", f"'{name}': a list ({expr_to_str(expr)}) must be passed to a function", op.loc)
                self.failed.add(key)
                return None
            if unit and val.unit and unit != val.unit:
                self.diags.error("E404", f"unit mismatch: '{name}' is declared in {unit} "
                                         f"but {expr_to_str(expr)} gives {val.unit}", op.loc)
            val = Value(val.v, unit or val.unit, op, val.trace)
        if key not in self.failed:
            self.memo[key] = val
        return val

    # --- 식 계산 ---
    def eval_expr(self, e, path):
        if isinstance(e, Literal):
            return Value(literal_to_py(e))
        if isinstance(e, Name):
            if e.name == "children":
                return ListValue([(c, None) for c in self.stage.prims[path].children])
            v = self.get(path, e.name)
            if v is None and (path, e.name) not in self.failed:
                self.diags.error("E403", f"<{path}> has no attribute '{e.name}'", e.loc)
            return v
        if isinstance(e, Member):
            items = []
            for c in self.stage.prims[path].children:
                if e.attr in self.stage.prims[c].resolved:
                    v = self.get(c, e.attr)
                    if v is not None:
                        items.append((c, v))
            return ListValue(items)
        if isinstance(e, Call):
            return self.call(e, path)
        return None

    def call(self, c: Call, path):
        args = [self.eval_expr(a, path) for a in c.args]
        if any(a is None for a in args):
            return None
        f = c.func

        if f in ("sum", "max", "min", "count"):
            lst = args[0]
            if not isinstance(lst, ListValue):
                self.diags.error("E403", f"{f}() expects a list like children.<attr>", c.loc)
                return None
            if f == "count":
                return Value(len(lst.items))
            nums = [v for _, v in lst.items]
            unit = self.common_unit([v.unit for v in nums], c)
            vals = [v.v for v in nums]
            res = sum(vals) if f == "sum" else (max(vals) if f == "max" else min(vals)) if vals else 0
            return Value(res, unit, trace=lst.items if f == "sum" else [])

        if f in ("fits", "remaining"):
            a, b = args
            if isinstance(a, ListValue) or isinstance(b, ListValue):
                self.diags.error("E403", f"{f}() expects two values, not lists", c.loc)
                return None
            unit = self.common_unit([a.unit, b.unit], c)
            if f == "fits":
                return Value(a.v <= b.v)
            return Value(b.v - a.v, unit)

        if f == "usage":
            if len(c.args) == 3:                 # usage(@파일@, </경로>, "속성")
                asset = c.args[0]
                if not (isinstance(asset, Literal) and asset.kind == "asset"):
                    self.diags.error("E403", "usage() with 3 arguments expects a file like @./snapshot.usda@ first", c.loc)
                    return None
                ev = self.load_external(asset.value, c)
                if ev is None:
                    return None
                target, attr = c.args[1], args[2]
            else:                                # usage(</경로>, "속성"): 같은 파일
                ev, target, attr = self, c.args[0], args[1]
            if not (isinstance(target, Literal) and target.kind == "path"):
                self.diags.error("E403", "usage() expects a prim path like </Metrics/com6>", c.loc)
                return None
            tpath = target.value
            if tpath not in ev.stage.prims:
                self.diags.error("E402", f"usage(): prim <{tpath}> does not exist in {ev.stage.root_file}", c.loc)
                return None
            v = ev.get(tpath, attr.v)
            if v is None:
                self.diags.error("E403", f"usage(): <{tpath}> has no attribute '{attr.v}'", c.loc)
            return v
        return None   # 알 수 없는 함수는 의미 분석(E106)에서 이미 보고됨

    def load_external(self, asset, c: Call):
        """스냅샷 파일을 읽어 1~4단계를 거친 뒤, 그 파일용 Evaluator를 돌려준다."""
        from .parser import parse            # 순환 import를 피하려고 함수 안에서 import
        from .scene import build_scene
        from .semantic import check
        path = os.path.normpath(os.path.join(self.base_dir, asset))
        if path not in self.external:
            if not os.path.isfile(path):
                self.diags.error("E405", f"usage(): cannot open snapshot file '{asset}'", c.loc)
                return None
            display = os.path.normpath(os.path.join(self.base_display, asset))
            with open(path, encoding="utf-8") as f:
                layer = parse(f.read(), display, self.diags)
            check(layer, self.diags)
            self.external[path] = Evaluator(build_scene(layer, display), self.diags,
                                            os.path.dirname(path), os.path.dirname(display))
        return self.external[path]

    def common_unit(self, units, c: Call):
        known = {u for u in units if u}
        if len(known) > 1:
            self.diags.error("E404", f"unit mismatch in {c.func}(): {' vs '.join(sorted(known))}", c.loc)
        return next(iter(known), None)


def evaluate(stage: Stage, diags: Diagnostics) -> Evaluator:
    return Evaluator(stage, diags).run()

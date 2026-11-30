"""5단계: 함수 평가 (Evaluation)

장면 트리에서 함수 호출식을 실제 값으로 계산한다.
장면 트리를 다 만든 '다음'이어야 한다: sum(children.draw)는 자식 prim들이 모두 있어야 계산할 수 있다.

함수형 특징:
  - 모든 내장함수는 순수 함수다. 같은 입력이면 항상 같은 결과.
  - 값은 한 번 계산되면 바뀌지 않는다 (memo에 저장해서 다시 씀).
  - 대입, 반복문, 값 변경이 없다. 의존 관계만 있다.

의존 관계: used가 다른 속성을 쓰면 그것부터 계산한다 (깊이 우선).
계산 중인 속성을 다시 만나면 순환(E401)이다.

스냅샷 읽기: usage(@./snapshot.usda@, </Metrics/com6>, "cpuUsage")
  다른 .usda 파일(모니터링 도구가 내보낸 사용량)을 읽어서 값을 가져온다.
  같은 스냅샷 파일이면 항상 같은 값 → 순수 함수. 스냅샷이 바뀌면 다시 컴파일한다.
"""
import os
from dataclasses import dataclass

from .ast_nodes import Call, Literal, Member, Name
from .lexer import read_source


@dataclass
class Value:
    v: object
    opinion: object = None      # 이 값이 적힌 곳 (오류 위치 표시용)


@dataclass
class ListValue:
    items: list                 # [(자식 경로, Value)]


def literal_to_py(lit):
    if lit.kind in ("tuple", "list"):
        return [literal_to_py(x) for x in lit.value]
    return lit.value


class Evaluator:
    def __init__(self, stage, diags, base_dir="."):
        self.stage = stage
        self.diags = diags
        self.base_dir = base_dir    # 스냅샷 파일 경로의 기준 폴더
        self.snapshots = {}         # 스냅샷 파일 경로 -> 그 파일의 Evaluator (한 번만 읽음)
        self.memo = {}              # (경로, 속성) -> Value
        self.stack = []             # 지금 계산 중인 (경로, 속성): 순환 검사용
        self.failed = set()

    def run(self):
        for prim in self.stage.walk():
            for name in prim.resolved:
                self.get(prim.path, name)
        return self

    def get(self, path, name):
        key = (path, name)
        if key in self.memo:
            return self.memo[key]
        prim = self.stage.prims.get(path)
        op = prim.resolved.get(name) if prim else None
        if op is None or op.value is None or key in self.failed:
            return None
        if key in self.stack:
            cycle = [*self.stack[self.stack.index(key):], key]
            self.diags.error("E401", "circular dependency: " + " → ".join(n for _, n in cycle), op.loc)
            self.failed.update(cycle)
            return None
        if isinstance(op.value, Literal):
            val = Value(literal_to_py(op.value), op)
        else:
            self.stack.append(key)
            result = self.eval_expr(op.value, path)
            self.stack.pop()
            if result is None:
                self.failed.add(key)
                return None
            val = Value(result.v, op)
        if key not in self.failed:
            self.memo[key] = val
        return val

    # --- 식 하나 계산 ---
    def eval_expr(self, e, path):
        if isinstance(e, Literal):
            return Value(literal_to_py(e))
        if isinstance(e, Name):
            v = self.get(path, e.name)
            if v is None and (path, e.name) not in self.failed:
                self.diags.error("E403", f"<{path}> has no attribute '{e.name}'", e.loc)
            return v
        if isinstance(e, Member):               # children.draw: draw가 있는 자식들의 값 목록
            children = self.stage.prims[path].children
            values = [(c, self.get(c, e.attr)) for c in children if e.attr in self.stage.prims[c].resolved]
            return ListValue([(c, v) for c, v in values if v is not None])
        return self.call(e, path)

    def call(self, c: Call, path):
        args = [self.eval_expr(a, path) for a in c.args]
        if any(a is None for a in args):
            return None
        f = c.func
        if f in ("sum", "max", "min", "count"):
            if not isinstance(args[0], ListValue):
                self.diags.error("E403", f"{f}() expects a list like children.<attr>", c.loc)
                return None
            nums = [v.v for _, v in args[0].items]
            if f == "count":
                return Value(len(nums))
            if f == "sum":
                return Value(sum(nums))
            return Value((max if f == "max" else min)(nums) if nums else 0)
        if f in ("fits", "remaining"):
            a, b = args
            if isinstance(a, ListValue) or isinstance(b, ListValue):
                self.diags.error("E403", f"{f}() expects two values, not lists", c.loc)
                return None
            return Value(a.v <= b.v) if f == "fits" else Value(b.v - a.v)
        return self.usage(c, args)

    def usage(self, c, args):
        """usage(@파일@, </경로>, "속성"): 스냅샷 파일에서 값 하나를 읽는다."""
        file, target, attr = c.args
        if not (isinstance(file, Literal) and file.kind == "asset" and isinstance(target, Literal)
                and target.kind == "path" and isinstance(attr, Literal) and attr.kind == "string"):
            self.diags.error("E403", 'usage() expects (@file@, </path>, "attribute")', c.loc)
            return None
        snap = self.load_snapshot(file.value, c)
        if snap is None:
            return None
        if target.value not in snap.stage.prims:
            self.diags.error("E402", f"usage(): prim <{target.value}> does not exist in {file.value}", c.loc)
            return None
        v = snap.get(target.value, args[2].v)
        if v is None:
            self.diags.error("E403", f"usage(): <{target.value}> has no attribute '{args[2].v}'", c.loc)
        return v

    def load_snapshot(self, asset, c):
        """스냅샷 파일을 읽어 lexer~scene 단계를 거친 뒤, 그 파일용 Evaluator를 돌려준다."""
        from .parser import parse  # 순환 import를 피하려고 함수 안에서 import
        from .scene import build_scene
        from .semantic import check
        path = os.path.normpath(os.path.join(self.base_dir, asset))
        if path not in self.snapshots:
            name = os.path.basename(path)
            if not os.path.isfile(path):
                self.diags.error("E405", f"usage(): cannot open snapshot file '{asset}'", c.loc)
                return None
            text = read_source(path, name, self.diags)
            if text is None:
                return None
            layer = parse(text, name, self.diags)
            check(layer, self.diags)
            self.snapshots[path] = Evaluator(build_scene(layer), self.diags, os.path.dirname(path))
        return self.snapshots[path]

"""usdcat --flatten 결과와 비교하는 도구 (검증용)

수업 마일스톤: "Composition and value resolution → composed tree, diffed against usdcat --flatten"

두 .usda 파일을 우리 파서로 읽어서 '의미'를 비교한다. 텍스트 diff가 아닌 이유:
  - usdcat은 3.0을 3으로, 속성 순서를 다르게 쓰는 등 표기가 다를 수 있다.
  - 중요한 건 prim 트리(경로·타입)와 속성 값이 같은지다.

사용법 (본인 PC에서 pip install usd-core 후):
  usdcat --flatten scene.usda > expected.usda
  python -m plenum build scene.usda -O0 -o ours.usda
  python -m plenum diff ours.usda expected.usda
"""
from .ast_nodes import Literal
from .diagnostics import Diagnostics
from .parser import parse


def norm(lit):
    """비교용으로 값 정규화: 숫자는 float, 튜플·리스트는 tuple, bool은 0/1."""
    if not isinstance(lit, Literal):
        return None
    k, v = lit.kind, lit.value
    if k in ("tuple", "list"):
        return tuple(norm(x) for x in v)
    if k in ("int", "float"):
        return round(float(v), 6)
    if k == "bool":
        return float(v)
    return v


def collect(layer):
    prims, attrs = {}, {}

    def walk(p, parent):
        path = f"{parent}/{p.name}"
        prims[path] = (p.specifier, p.type_name)
        for pr in p.properties:
            attrs[f"{path}.{pr.name}"] = (pr.type_name, norm(pr.value))
        for c in p.children:
            walk(c, path)
    for p in layer.prims:
        walk(p, "")
    return prims, attrs


def diff_files(path_a, path_b) -> tuple[str, int]:
    diags = Diagnostics()
    with open(path_a, encoding="utf-8") as f:
        la = parse(f.read(), path_a, diags)
    with open(path_b, encoding="utf-8") as f:
        lb = parse(f.read(), path_b, diags)
    pa, aa = collect(la)
    pb, ab = collect(lb)
    out = [f"Comparing {path_a}  vs  {path_b}"]
    if diags.items:
        out.append("(parse problems — results may be incomplete)")
        out.append(diags.format())
    n = 0
    for p in sorted(set(pa) | set(pb)):
        if p not in pb:
            out.append(f"  only in A: prim {p}"); n += 1
        elif p not in pa:
            out.append(f"  only in B: prim {p}"); n += 1
        elif pa[p][1] != pb[p][1]:
            out.append(f"  prim type differs at {p}: {pa[p][1]} vs {pb[p][1]}"); n += 1
    for a in sorted(set(aa) | set(ab)):
        if a not in ab:
            out.append(f"  only in A: {a} = {aa[a][1]}"); n += 1
        elif a not in aa:
            out.append(f"  only in B: {a} = {ab[a][1]}"); n += 1
        elif aa[a][1] != ab[a][1]:
            out.append(f"  value differs at {a}: {aa[a][1]} vs {ab[a][1]}"); n += 1
        elif aa[a][0] != ab[a][0]:
            out.append(f"  type differs at {a}: {aa[a][0]} vs {ab[a][0]}"); n += 1
    out.append(f"Result: {'identical' if n == 0 else f'{n} difference(s)'} "
               f"({len(pa)} prims, {len(aa)} attributes in A)")
    return "\n".join(out) + "\n", n

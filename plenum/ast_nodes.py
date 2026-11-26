"""AST(추상 구문 트리) 노드 정의.

AST는 '언어 구조' 기준으로 나뉜다. 어떤 prim이 서버인지 랙인지는
여기서 알 수 없다. 그건 composition 이후(reference를 해석한 뒤)에 정해진다.

    Layer           파일 하나 (subLayers, defaultPrim 포함)
    PrimSpec        def/over/class 블록 하나
    VariantSetSpec  variantSet "spec" = { "cpu" {...} "gpu" {...} }
    Property        attribute 또는 relationship 한 줄
    Expr            값: Literal / Name / Member / Call
"""
from dataclasses import dataclass, field

from .diagnostics import Loc


# ---------- 값(식) ----------
@dataclass
class Literal:
    kind: str        # int, float, string, bool, tuple, list, path, asset, dict
    value: object
    loc: Loc


@dataclass
class Name:
    """같은 prim의 다른 속성 이름. 예: fits(used, powerLimit)의 used"""
    name: str
    loc: Loc


@dataclass
class Member:
    """children.draw 형태. 지금은 obj가 'children'인 경우만 쓴다."""
    obj: str
    attr: str
    loc: Loc


@dataclass
class Call:
    """내장함수 호출. 예: sum(children.draw)"""
    func: str
    args: list
    loc: Loc


def expr_to_str(e) -> str:
    """식을 다시 소스 코드 모양의 문자열로 (오류 메시지·출력용)."""
    if isinstance(e, Literal):
        return format_literal(e)
    if isinstance(e, Name):
        return e.name
    if isinstance(e, Member):
        return f"{e.obj}.{e.attr}"
    if isinstance(e, Call):
        return f"{e.func}({', '.join(expr_to_str(a) for a in e.args)})"
    return str(e)


def format_literal(lit: Literal) -> str:
    k, v = lit.kind, lit.value
    if k == "string":
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if k == "bool":
        return "1" if v else "0"
    if k == "path":
        return f"<{v}>"
    if k == "asset":
        return f"@{v}@"
    if k == "tuple":
        return "(" + ", ".join(format_literal(x) for x in v) + ")"
    if k == "list":
        return "[" + ", ".join(format_literal(x) for x in v) + "]"
    if k == "float":
        return f"{v:g}" if v == int(v) and abs(v) < 1e15 else repr(v)
    return str(v)


# ---------- 구조 ----------
@dataclass
class Property:
    type_name: str           # "double", "int[]", "rel" ...
    name: str
    value: object | None     # Expr 또는 None (선언만 한 경우)
    loc: Loc
    custom_data: dict = field(default_factory=dict)   # {"unit": "W"}
    is_rel: bool = False
    uniform: bool = False
    custom: bool = False     # 'custom' 키워드: 스키마에 없는 사용자 정의 속성임을 표시


@dataclass
class Reference:
    asset: str               # "./classes/rack.usda"
    prim_path: str | None    # "/Rack" 또는 None(=defaultPrim 사용)
    loc: Loc


@dataclass
class VariantSpec:
    name: str
    loc: Loc
    properties: list = field(default_factory=list)
    children: list = field(default_factory=list)
    variant_sets: list = field(default_factory=list)


@dataclass
class VariantSetSpec:
    name: str
    loc: Loc
    variants: list = field(default_factory=list)   # list[VariantSpec]


@dataclass
class PrimSpec:
    specifier: str           # "def" | "over" | "class"
    type_name: str | None    # "Xform" ... 또는 None
    name: str
    loc: Loc
    references: list = field(default_factory=list)          # list[Reference]
    variant_selections: dict = field(default_factory=dict)  # set -> (variant, Loc)
    variant_set_names: list = field(default_factory=list)   # variantSets = [...]
    properties: list = field(default_factory=list)
    children: list = field(default_factory=list)
    variant_sets: list = field(default_factory=list)


@dataclass
class Layer:
    file: str
    sublayers: list = field(default_factory=list)    # list[(asset, Loc)]
    default_prim: str | None = None
    prims: list = field(default_factory=list)


# ---------- AST 출력 (--emit ast) ----------
def dump_ast(layer: Layer) -> str:
    out = [f"Layer({layer.file})"]
    if layer.sublayers:
        out.append("  subLayers: " + ", ".join(a for a, _ in layer.sublayers))
    if layer.default_prim:
        out.append(f"  defaultPrim: {layer.default_prim}")

    def prim(p: PrimSpec, ind):
        t = f", {p.type_name}" if p.type_name else ""
        out.append(f"{ind}Prim({p.specifier}{t}, \"{p.name}\")")
        for r in p.references:
            out.append(f"{ind}  ├─ Metadata: references = {r.asset}{'<' + r.prim_path + '>' if r.prim_path else ''}")
        for s, (v, _) in p.variant_selections.items():
            out.append(f"{ind}  ├─ Metadata: variant {s} = \"{v}\"")
        body(p, ind)

    def body(node, ind):
        for pr in node.properties:
            val = expr_to_str(pr.value) if pr.value is not None else "<none>"
            kind = "Relationship" if pr.is_rel else "Attribute"
            unit = f" [{pr.custom_data['unit']}]" if "unit" in pr.custom_data else ""
            out.append(f"{ind}  ├─ {kind}({pr.type_name}, {pr.name}, {val}){unit}")
        for vs in node.variant_sets:
            out.append(f"{ind}  ├─ VariantSet(\"{vs.name}\")")
            for v in vs.variants:
                out.append(f"{ind}  │   └─ Variant(\"{v.name}\")")
                body(v, ind + "  │     ")
        for c in node.children:
            prim(c, ind + "  ")

    for p in layer.prims:
        prim(p, "  ")
    return "\n".join(out)

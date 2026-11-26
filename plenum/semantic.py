"""3단계: 의미 분석 (Semantic Analysis) - 파일 하나 단위

문법은 맞지만 규칙을 어기는 코드를 찾는다. 이 단계는 파일 하나만 보고
판단할 수 있는 것만 검사한다. 여러 파일을 합쳐야 알 수 있는 것
(rel 대상 존재 여부, 없는 variant, 순환 참조, Mesh 인덱스 범위 등)은
composition 다음의 stage_checks.py에서 검사한다.

심볼 테이블 (경로 기반)
    파일 안의 모든 prim과 속성을 '전체 경로'를 키로 등록한다.
        /DC/Room1/A1               prim  Xform
        /DC/Room1/A1.totalU        attr  int
        /Server{spec=gpu}.draw     attr  double   (variant마다 별도 이름공간)
    같은 경로가 두 번 등록되면 = 같은 부모 아래 이름 중복 (E104, E109).
    python -m plenum emit symbols FILE 로 볼 수 있다.

스키마
    prim 타입마다 쓸 수 있는 속성 이름과 타입이 정해져 있다 (USD 스키마 축소판).
    여기에 Plenum 데이터센터 속성(slot, draw ...)을 모든 prim에 허용한다.
    스키마에 없는 이름은 'custom' 키워드로 사용자 정의임을 밝혀야 한다.
    그렇지 않으면 E112 (오타일 가능성이 높으므로 비슷한 이름을 제안).
"""
import difflib
from dataclasses import dataclass

from .ast_nodes import Call, Layer, Literal, Member, Name, PrimSpec
from .diagnostics import Diagnostics, Loc

PRIM_TYPES = {"Xform", "Scope", "Mesh", "Cube", "Sphere"}

SCALAR_TYPES = {"int", "float", "double", "string", "token", "bool", "asset"}
VECTOR_TYPES = {"float3", "double3", "color3f", "point3f", "normal3f", "vector3f"}
ALL_TYPES = SCALAR_TYPES | VECTOR_TYPES | {t + "[]" for t in SCALAR_TYPES | VECTOR_TYPES} | {"rel"}
NUMERIC = {"int", "float", "double"}

# ---- 스키마: 속성 이름 -> 허용 타입 ----
IMAGEABLE = {"visibility": {"token"}, "purpose": {"token"}}
XFORMABLE = {**IMAGEABLE, "xformOpOrder": {"token[]"}}
GPRIM = {**XFORMABLE, "displayColor": {"color3f", "color3f[]"}, "primvars:displayColor": {"color3f[]"},
         "doubleSided": {"bool"}, "extent": {"float3[]"}}
PRIM_ATTRS = {
    "Scope": IMAGEABLE,                       # Scope는 변환(transform)이 없다
    "Xform": XFORMABLE,
    "Cube": {**GPRIM, "size": {"double"}},
    "Sphere": {**GPRIM, "radius": {"double"}},
    "Mesh": {**GPRIM, "points": {"point3f[]"}, "faceVertexCounts": {"int[]"},
             "faceVertexIndices": {"int[]"}, "normals": {"normal3f[]"}},
}
ANY_PRIM_ATTRS = {k: v for d in PRIM_ATTRS.values() for k, v in d.items()}

# Plenum 데이터센터 스키마: 어떤 prim에나 붙일 수 있다 (USD의 applied API schema와 같은 개념)
DC_ATTRS = {
    "slot": {"int"}, "heightU": {"int"}, "totalU": {"int"}, "powerLimit": {"double"},
    "used": {"double"}, "headroom": {"double"}, "machines": {"int"},
    "cores": {"int"}, "memoryGB": {"int"}, "draw": {"double"}, "status": {"string", "token"},
    "reqCores": {"int"}, "reqMemoryGB": {"int"}, "cpuUsage": {"double"}, "target": {"rel"},
}

# 이름공간(namespace): 접두어로 시작하는 이름은 이 타입이면 허용 (None = 아무 타입)
NAMESPACES = {"xformOp:": {"float3", "double3"}, "check:": {"bool"}, "primvars:": None, "material:": {"rel"}}

# 정해진 값만 허용하는 token/string 속성
ALLOWED_VALUES = {"visibility": {"inherited", "invisible"}, "purpose": {"default", "render", "proxy", "guide"},
                  "status": {"up", "down", "maintenance"}}

# 내장함수: 이름 -> (인자 개수, 결과 타입 종류)
BUILTINS = {
    "sum": (1, "number"), "max": (1, "number"), "min": (1, "number"),
    "count": (1, "number"), "fits": (2, "bool"), "remaining": (2, "number"),
    "usage": (2, "number"),
}

# 데이터센터 도메인 규칙: 양수 / 음수 불가
POSITIVE = {"slot", "heightU", "totalU", "cores", "memoryGB", "reqCores", "reqMemoryGB"}
NON_NEGATIVE = {"draw", "powerLimit"}


def literal_matches(type_name: str, lit: Literal) -> bool:
    """리터럴 값이 선언된 타입에 맞는지."""
    if type_name.endswith("[]"):
        base = type_name[:-2]
        return lit.kind == "list" and all(literal_matches(base, x) for x in lit.value)
    k = lit.kind
    if type_name == "int":
        return k == "int"
    if type_name in ("float", "double"):
        return k in ("int", "float")
    if type_name in ("string", "token"):
        return k == "string"
    if type_name == "bool":
        return k == "bool" or (k == "int" and lit.value in (0, 1))
    if type_name == "asset":
        return k == "asset"
    if type_name in VECTOR_TYPES:
        return k == "tuple" and len(lit.value) == 3 and all(x.kind in ("int", "float") for x in lit.value)
    return True


def describe_literal(lit: Literal) -> str:
    if lit.kind == "tuple":
        return f"tuple of {len(lit.value)}"
    return lit.kind


@dataclass
class Symbol:
    path: str
    kind: str          # "prim" 또는 "attr"
    type_name: str | None
    loc: Loc


class SymbolTable:
    """경로 -> Symbol. 같은 경로를 두 번 선언하면 기존 Symbol을 돌려준다."""

    def __init__(self):
        self.table: dict[str, Symbol] = {}

    def declare(self, sym: Symbol) -> Symbol | None:
        if sym.path in self.table:
            return self.table[sym.path]
        self.table[sym.path] = sym
        return None

    def dump(self) -> str:
        return "\n".join(f"{s.path:<44} {s.kind:<5} {s.type_name or '-':<12} {s.loc}"
                         for s in self.table.values())


class SemanticChecker:
    def __init__(self, diags: Diagnostics):
        self.diags = diags
        self.symbols = SymbolTable()

    def check_layer(self, layer: Layer):
        for p in layer.prims:
            self.check_prim(p, "")

    def check_prim(self, p: PrimSpec, parent: str):
        path = f"{parent}/{p.name}"
        prev = self.symbols.declare(Symbol(path, "prim", p.type_name, p.loc))
        if prev:
            self.diags.error("E104", f"duplicate prim name '{p.name}' under '{parent or '/'}' "
                                     f"(first defined at {prev.loc})", p.loc)
        if p.type_name is None and p.specifier == "def":
            self.diags.error("E107", f"'def \"{p.name}\"' needs a prim type "
                                     f"({', '.join(sorted(PRIM_TYPES))})", p.loc)
        elif p.type_name is not None and p.type_name not in PRIM_TYPES:
            self.diags.error("E101", f"unknown prim type '{p.type_name}' "
                                     f"(allowed: {', '.join(sorted(PRIM_TYPES))})", p.loc)
        declared = set(p.variant_set_names)
        for vs in p.variant_sets:
            if vs.name not in declared:
                self.diags.warning("W103", f"variantSet \"{vs.name}\" is not listed in variantSets metadata", vs.loc)
            names = [v.name for v in vs.variants]
            for s, (sel, loc) in p.variant_selections.items():
                if s == vs.name and sel not in names:
                    self.diags.error("E202", f"variant '{sel}' not found in variantSet '{s}' "
                                             f"(available: {', '.join(names)})", loc)
        ptype = p.type_name if p.type_name in PRIM_TYPES else None
        self.check_body(p, path, path, ptype)

    def check_body(self, node, prim_path, scope_path, prim_type):
        """prim 또는 variant 본문. scope_path는 심볼 테이블용 (variant면 {set=name}이 붙음)."""
        for pr in node.properties:
            prev = self.symbols.declare(Symbol(f"{scope_path}.{pr.name}", "attr", pr.type_name, pr.loc))
            if prev:
                self.diags.error("E109", f"duplicate property '{pr.name}' (first defined at {prev.loc})", pr.loc)
            self.check_property(pr, prim_type)
        for c in node.children:
            self.check_prim(c, scope_path)
        for vs in node.variant_sets:
            for v in vs.variants:
                vscope = f"{scope_path}{{{vs.name}={v.name}}}"
                self.check_body(v, prim_path, vscope, prim_type)

    # --- 속성 하나 ---
    def expected_types(self, name, prim_type):
        """스키마에서 허용 타입을 찾는다. 모르는 이름이면 None."""
        for prefix, types in NAMESPACES.items():
            if name.startswith(prefix):
                return types or ALL_TYPES
        if name in DC_ATTRS:
            return DC_ATTRS[name]
        if prim_type is None:                       # over처럼 타입을 모르는 경우: 너그럽게
            return ANY_PRIM_ATTRS.get(name)
        return PRIM_ATTRS[prim_type].get(name)

    def check_property(self, pr, prim_type):
        if pr.type_name not in ALL_TYPES:
            self.diags.error("E108", f"unknown attribute type '{pr.type_name}'", pr.loc)
            return
        if prim_type == "Scope" and pr.name.startswith("xformOp"):
            self.diags.error("E112", f"'{pr.name}': a Scope has no transform (use Xform)", pr.loc)
        elif not pr.custom:
            want = self.expected_types(pr.name, prim_type)
            if want is None:
                known = set(DC_ATTRS) | set(PRIM_ATTRS.get(prim_type, ANY_PRIM_ATTRS))
                hint = difflib.get_close_matches(pr.name, known, n=1)
                tip = f"; did you mean '{hint[0]}'?" if hint else "; declare it with 'custom' if it is user-defined"
                where = f" on {prim_type}" if prim_type else ""
                self.diags.error("E112", f"unknown attribute name '{pr.name}'{where}{tip}", pr.loc)
            elif pr.type_name not in want:
                owner = f"{prim_type}.{pr.name}" if prim_type and pr.name in PRIM_ATTRS[prim_type] else pr.name
                self.diags.error("E102", f"{owner} must be {' or '.join(sorted(want))}, not {pr.type_name}", pr.loc)
        self.check_value(pr)

    def check_value(self, pr):
        v = pr.value
        if v is None:
            return
        if pr.is_rel:
            targets = v.value if v.kind == "list" else [v]
            for t in targets:
                if not str(t.value).startswith("/"):
                    self.diags.error("E111", f"relationship target <{t.value}> must be an absolute path", t.loc)
            return
        if isinstance(v, Literal):
            if not literal_matches(pr.type_name, v):
                self.diags.error("E102", f"type mismatch: '{pr.name}' expects {pr.type_name}, "
                                         f"got {describe_literal(v)}", v.loc)
            elif pr.name in POSITIVE and v.kind == "int" and v.value < 1:
                self.diags.error("E105", f"'{pr.name}' must be a positive integer, got {v.value}", v.loc)
            elif pr.name in NON_NEGATIVE and v.kind in ("int", "float") and v.value < 0:
                self.diags.error("E105", f"'{pr.name}' must not be negative, got {v.value}", v.loc)
            elif pr.name in ALLOWED_VALUES and v.kind == "string" and v.value not in ALLOWED_VALUES[pr.name]:
                self.diags.error("E113", f"invalid value \"{v.value}\" for '{pr.name}' "
                                         f"(allowed: {', '.join(sorted(ALLOWED_VALUES[pr.name]))})", v.loc)
        elif isinstance(v, Call):
            self.check_call(v)
            kind = BUILTINS.get(v.func, (0, None))[1]
            if kind == "bool" and pr.type_name != "bool":
                self.diags.error("E102", f"type mismatch: {v.func}() returns bool, but '{pr.name}' is {pr.type_name}", v.loc)
            if kind == "number" and pr.type_name not in NUMERIC:
                self.diags.error("E102", f"type mismatch: {v.func}() returns a number, but '{pr.name}' is {pr.type_name}", v.loc)
        elif isinstance(v, (Name, Member)):
            self.diags.error("E102", f"'{pr.name}': a bare name is only allowed inside a function call", v.loc)

    def check_call(self, c: Call):
        if c.func not in BUILTINS:
            self.diags.error("E106", f"unknown built-in function '{c.func}' "
                                     f"(available: {', '.join(BUILTINS)})", c.loc)
            return
        n = BUILTINS[c.func][0]
        if len(c.args) != n:
            self.diags.error("E110", f"{c.func}() takes {n} argument(s), got {len(c.args)}", c.loc)
        for a in c.args:
            if isinstance(a, Call):
                self.check_call(a)
            if isinstance(a, Member) and a.obj != "children":
                self.diags.error("E403", f"'{a.obj}.{a.attr}': only 'children.<attr>' is supported", a.loc)


def check(layer: Layer, diags: Diagnostics) -> SymbolTable:
    c = SemanticChecker(diags)
    c.check_layer(layer)
    return c.symbols

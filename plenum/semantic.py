"""3단계: 의미 분석 (Semantic Analysis) - 파일 하나 단위

문법은 맞지만 규칙을 어기는 코드를 찾고, 검사하면서 알게 된 정보를 AST에 적어 넣는다.
정보가 채워진 AST(annotated AST)가 이 컴파일러의 IR이다 (ir.py가 출력).

심볼 테이블 (경로 기반)
    파일 안의 모든 prim과 속성을 '전체 경로'를 키로 등록한다.
        /DC/Room1/A1               prim  Rack
        /DC/Room1/A1.totalU        attr  int
        /Server{spec=gpu}.draw     attr  double   (variant마다 별도 이름공간)
    같은 경로가 두 번 등록되면 = 같은 부모 아래 이름 중복 (SEM103, SEM104).

이름 검사 (SEM105)
    함수 인자에 쓴 이름(fits(used, powerLimit)의 used)은 같은 prim의 속성이어야 한다.
    prim 본문의 속성을 먼저 모두 등록한 뒤 이름을 찾으므로, 뒤에 선언된 속성도 가리킬 수 있다.
    variant 본문 안에서는 그 variant → 바깥 prim 순서로 찾는다.
    over prim이나 references가 있는 prim은 속성이 다른 파일에서 올 수 있으므로,
    이 파일에서 찾지 못한 이름을 오류로 보지 않고 external로 표시한다.

데이터센터 스키마
    prim 타입은 Datacenter, Room, Rack, Server, Job, Group 여섯 가지다.
    타입마다 쓸 수 있는 속성 이름과 값 타입이 정해져 있다 (SCHEMA).
    스키마에 없는 이름은 'custom'으로 사용자 정의임을 밝혀야 한다. 아니면 SEM106 (비슷한 이름 제안).
    어느 타입 안에 들어갈 수 있는지도 정해져 있다 (PARENTS). 예: Server는 Rack 안에만 (SEM107).

데이터센터 규칙 (SEM5xx, rules.py)
    위 검사가 오류 없이 끝나면 마지막 패스로 슬롯 겹침, 랙 높이 초과, 작업 대상을 검사한다.

AST에 적는 것
    PrimSpec.path, Property.path   전체 경로
    Property.cast                  암시적 변환 (double powerLimit = 3000 → "int -> double", 값도 3000.0으로)
    Name.decl / Name.external      이름이 가리키는 선언
    Member.owner                   children이 누구의 자식인지 (/Rack → /Rack/*.draw)
    Call.type                      함수 결과 타입
"""
import difflib
from dataclasses import dataclass

from .ast_nodes import Call, Layer, Literal, Member, Name, PrimSpec
from .diagnostics import Diagnostics, Loc
from .rules import check_rules

VALUE_TYPES = {"int", "double", "string", "bool", "rel"}
NUMERIC = {"int", "double"}

# ---- 데이터센터 스키마: prim 타입 -> {속성 이름: 값 타입} ----
POWER = {"powerLimit": "double", "used": "double", "headroom": "double"}
SCHEMA = {
    "Datacenter": POWER,
    "Room": POWER,
    "Rack": {"totalU": "int", "machines": "int", **POWER},
    "Server": {"slot": "int", "heightU": "int", "cores": "int", "memoryGB": "int",
               "draw": "double", "status": "string", "cpuUsage": "double"},
    "Job": {"reqCores": "int", "reqMemoryGB": "int", "target": "rel"},
    "Group": {},                     # 묶음용. custom 속성만 쓴다 (예: 모니터링 규칙)
}
PRIM_TYPES = list(SCHEMA)
ANY_TYPE = {k: v for attrs in SCHEMA.values() for k, v in attrs.items()}   # over처럼 타입을 모를 때
NAMESPACES = {"check:": "bool"}      # check:power 같은 규칙은 어느 prim에나 쓸 수 있다

# prim 타입 -> 바로 위(부모)에 올 수 있는 타입. 파일 맨 위에는 무엇이든 올 수 있다 (클래스 파일).
PARENTS = {
    "Datacenter": {"Group"},
    "Room": {"Datacenter", "Group"},
    "Rack": {"Room", "Group"},
    "Server": {"Rack"},
    "Job": {"Group"},
    "Group": {"Datacenter", "Room", "Group"},
}

ALLOWED_VALUES = {"status": {"up", "down", "maintenance"}}
POSITIVE = {"slot", "heightU", "totalU", "cores", "memoryGB", "reqCores", "reqMemoryGB"}
NON_NEGATIVE = {"draw", "powerLimit"}

# 내장함수: 이름 -> (인자 모양, 결과 타입)
#   children : 인자 하나, children.<속성>
#   numbers  : 인자 둘, 둘 다 숫자 (숫자 리터럴, 숫자 속성 이름, 숫자를 돌려주는 함수)
#   usage    : 인자 둘, </prim 경로>와 "속성 이름"
BUILTINS = {
    "sum": ("children", "double"), "max": ("children", "double"), "min": ("children", "double"),
    "count": ("children", "int"), "fits": ("numbers", "bool"), "remaining": ("numbers", "double"),
    "usage": ("usage", "double"),
}
ARG_COUNT = {"children": 1, "numbers": 2, "usage": 2}


def literal_matches(type_name: str, lit: Literal) -> bool:
    """리터럴 값이 선언된 타입에 맞는지."""
    k = lit.kind
    if type_name == "int":
        return k == "int"
    if type_name == "double":
        return k in ("int", "float")
    if type_name == "string":
        return k == "string"
    return k == "bool" or (k == "int" and lit.value in (0, 1))     # bool


def convert(type_name: str, lit: Literal) -> Literal:
    """타입에 맞는 리터럴을 그 타입의 값으로 바꾼다: double 자리의 3 → 3.0, bool 자리의 1 → true."""
    if lit.kind == "int" and type_name == "double":
        return Literal("float", float(lit.value), lit.loc)
    if lit.kind == "int" and type_name == "bool":
        return Literal("bool", bool(lit.value), lit.loc)
    return lit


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

    def lookup(self, path: str) -> Symbol | None:
        return self.table.get(path)

    def dump(self) -> str:
        return "\n".join(f"{s.path:<44} {s.kind:<5} {s.type_name or '-':<12} {s.loc.line}:{s.loc.col}"
                         for s in self.table.values())


@dataclass
class Scope:
    """지금 검사하는 본문의 문맥."""
    prim_path: str        # 본문을 가진 prim의 경로 (children.x의 주인)
    prim_type: str | None # 데이터센터 타입. over이거나 타입이 틀렸으면 None
    names: list           # 이름을 찾을 경로들, 안쪽부터 (variant 안이면 [/S{spec=gpu}, /S])
    open: bool            # over 또는 references: 이 파일에 없는 속성이 있을 수 있음


class SemanticChecker:
    def __init__(self, diags: Diagnostics):
        self.diags = diags
        self.symbols = SymbolTable()

    def check_layer(self, layer: Layer):
        for p in layer.prims:
            self.check_prim(p, "", None)

    # --- prim ---
    def check_prim(self, p: PrimSpec, parent: str, parent_type: str | None):
        path = p.path = f"{parent}/{p.name}"
        prev = self.symbols.declare(Symbol(path, "prim", p.type_name, p.loc))
        if prev:
            self.diags.error("SEM103", f"duplicate prim name '{p.name}' under '{parent or '/'}' "
                                       f"(first defined at line {prev.loc.line})", p.loc)
            return      # 본문은 검사하지 않는다: 경로가 같아서 속성마다 SEM104가 연달아 나오기 때문
        if p.type_name is None and p.specifier == "def":
            self.diags.error("SEM102", f"'def \"{p.name}\"' needs a prim type ({', '.join(PRIM_TYPES)})", p.loc)
        elif p.type_name is not None and p.type_name not in SCHEMA:
            self.diags.error("SEM101", f"unknown prim type '{p.type_name}' (allowed: {', '.join(PRIM_TYPES)})",
                             p.loc)
        ptype = p.type_name if p.type_name in SCHEMA else None
        if ptype and parent_type and parent_type not in PARENTS[ptype]:
            self.diags.error("SEM107", f"a {ptype} cannot be placed inside a {parent_type} "
                                       f"(allowed parents: {', '.join(sorted(PARENTS[ptype]))})", p.loc)
        for vs in p.variant_sets:
            if vs.name not in p.variant_set_names:
                self.diags.error("SEM402", f"variantSet \"{vs.name}\" is not listed in the prim's "
                                           f"variantSets metadata", vs.loc)
            names = [v.name for v in vs.variants]
            for s, (sel, loc) in p.variant_selections.items():
                if s == vs.name and sel not in names:
                    self.diags.error("SEM401", f"variant '{sel}' not found in variantSet '{s}' "
                                               f"(available: {', '.join(names)})", loc)
        self.check_body(p, Scope(path, ptype, [path], p.specifier == "over" or bool(p.references)))

    def check_body(self, node, scope: Scope):
        """prim 또는 variant 본문. 속성을 모두 등록한 다음에 값을 검사한다 (뒤의 속성도 이름으로 쓸 수 있게)."""
        here = scope.names[0]
        for pr in node.properties:
            pr.path = f"{here}.{pr.name}"
            prev = self.symbols.declare(Symbol(pr.path, "attr", pr.type_name, pr.loc))
            if prev:
                self.diags.error("SEM104", f"duplicate property '{pr.name}' "
                                           f"(first defined at line {prev.loc.line})", pr.loc)
        for pr in node.properties:
            self.check_property(pr, scope)
        for c in node.children:
            self.check_prim(c, here, scope.prim_type)
        for vs in node.variant_sets:
            for v in vs.variants:
                inner = f"{here}{{{vs.name}={v.name}}}"
                self.check_body(v, Scope(scope.prim_path, scope.prim_type, [inner, *scope.names], scope.open))

    # --- 속성 하나 ---
    def schema_type(self, name, prim_type):
        """스키마가 정한 값 타입. 스키마에 없는 이름이면 None."""
        for prefix, t in NAMESPACES.items():
            if name.startswith(prefix):
                return t
        return (SCHEMA[prim_type] if prim_type else ANY_TYPE).get(name)

    def check_property(self, pr, scope: Scope):
        if pr.type_name not in VALUE_TYPES:
            self.diags.error("SEM201", f"unknown value type '{pr.type_name}' "
                                       f"(allowed: int, double, string, bool, rel)", pr.loc)
            return
        if not pr.custom:
            want = self.schema_type(pr.name, scope.prim_type)
            if want is None:
                known = SCHEMA[scope.prim_type] if scope.prim_type else ANY_TYPE
                hint = difflib.get_close_matches(pr.name, known, n=1)
                tip = f"; did you mean '{hint[0]}'?" if hint else "; declare it with 'custom' if it is user-defined"
                where = f" for a {scope.prim_type}" if scope.prim_type else ""
                self.diags.error("SEM106", f"unknown attribute name '{pr.name}'{where}{tip}", pr.loc)
            elif pr.type_name != want:
                self.diags.error("SEM202", f"'{pr.name}' must be declared as {want}, not {pr.type_name}", pr.loc)
        self.check_value(pr, scope)

    def check_value(self, pr, scope: Scope):
        v = pr.value
        if v is None:
            return
        if pr.is_rel:
            targets = v.value if isinstance(v, Literal) and v.kind == "list" else [v]
            for t in targets:
                if not (isinstance(t, Literal) and t.kind == "path" and str(t.value).startswith("/")):
                    self.diags.error("SEM206", "relationship target must be an absolute prim path like </A/B>",
                                     t.loc)
            return
        if isinstance(v, Literal):
            if not literal_matches(pr.type_name, v):
                self.diags.error("SEM203", f"type mismatch: '{pr.name}' is {pr.type_name}, "
                                           f"but the value is {v.kind}", v.loc)
                return
            if pr.name in POSITIVE and v.kind == "int" and v.value < 1:
                self.diags.error("SEM204", f"'{pr.name}' must be a positive integer, got {v.value}", v.loc)
            elif pr.name in NON_NEGATIVE and v.kind in ("int", "float") and v.value < 0:
                self.diags.error("SEM204", f"'{pr.name}' must not be negative, got {v.value}", v.loc)
            elif pr.name in ALLOWED_VALUES and v.kind == "string" and v.value not in ALLOWED_VALUES[pr.name]:
                self.diags.error("SEM205", f"invalid value \"{v.value}\" for '{pr.name}' "
                                           f"(allowed: {', '.join(sorted(ALLOWED_VALUES[pr.name]))})", v.loc)
            pr.value = convert(pr.type_name, v)
            if v.kind != pr.value.kind:
                pr.cast = f"{v.kind} -> {pr.type_name}"
        elif isinstance(v, Call):
            got = self.check_call(v, scope)
            if got is None or got == pr.type_name:
                return
            if got == "int" and pr.type_name == "double":
                pr.cast = "int -> double"
            else:
                self.diags.error("SEM203", f"type mismatch: '{pr.name}' is {pr.type_name}, "
                                           f"but {v.func}() returns {got}", v.loc)
        else:
            self.diags.error("SEM304", f"'{pr.name}': a name can only be used as a function argument", v.loc)

    # --- 함수 호출 ---
    def check_call(self, c: Call, scope: Scope) -> str | None:
        """인자를 검사하고 결과 타입을 돌려준다 (모르는 함수면 None)."""
        if c.func not in BUILTINS:
            self.diags.error("SEM301", f"unknown built-in function '{c.func}' "
                                       f"(available: {', '.join(BUILTINS)})", c.loc)
            return None
        shape, c.type = BUILTINS[c.func]
        n = ARG_COUNT[shape]
        if len(c.args) != n:
            self.diags.error("SEM302", f"{c.func}() takes {n} argument(s), got {len(c.args)}", c.loc)
            return c.type
        if shape == "children":
            a = c.args[0]
            if isinstance(a, Member) and a.obj == "children":
                a.owner = scope.prim_path
            else:
                self.diags.error("SEM303", f"{c.func}() expects children.<attribute>", a.loc)
        elif shape == "usage":
            path, attr = c.args
            if not (isinstance(path, Literal) and path.kind == "path"):
                self.diags.error("SEM303", "usage() expects a prim path like </A/B> first", path.loc)
            if not (isinstance(attr, Literal) and attr.kind == "string"):
                self.diags.error("SEM303", "usage() expects an attribute name in quotes second", attr.loc)
        else:
            for a in c.args:
                self.check_number(c.func, a, scope)
        return c.type

    def check_number(self, func, a, scope: Scope):
        """fits / remaining의 인자 하나가 숫자인지."""
        if isinstance(a, Literal):
            ok, what = a.kind in ("int", "float"), a.kind
        elif isinstance(a, Name):
            t = self.resolve(a, scope)
            ok, what = t is None or t in NUMERIC, f"'{a.name}' ({t})"
        elif isinstance(a, Call):
            t = self.check_call(a, scope)
            ok, what = t is None or t in NUMERIC, f"{a.func}() ({t})"
        else:
            ok, what = False, f"{a.obj}.{a.attr}"
        if not ok:
            self.diags.error("SEM303", f"{func}() needs numbers, got {what}", a.loc)

    def resolve(self, n: Name, scope: Scope) -> str | None:
        """이름을 선언에 연결한다. 찾은 속성의 타입을 돌려준다."""
        for where in scope.names:
            sym = self.symbols.lookup(f"{where}.{n.name}")
            if sym:
                n.decl = sym
                return sym.type_name
        if scope.open:
            n.external = True
        else:
            self.diags.error("SEM105", f"undefined name '{n.name}' (no attribute '{n.name}' "
                                       f"in prim {scope.names[0]})", n.loc)
        return None


def check(layer: Layer, diags: Diagnostics) -> SymbolTable:
    c = SemanticChecker(diags)
    c.check_layer(layer)
    if not diags.has_errors():          # 이름·타입이 틀린 상태에서 규칙을 보면 엉뚱한 오류가 연달아 나온다
        check_rules(layer, c.symbols, diags)
    return c.symbols

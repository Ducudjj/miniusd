"""2단계 (뒷부분): Lark 파스 트리 → AST

Lark가 만든 트리(lark.Tree)는 문법 규칙 모양 그대로다. 여기서 Lark의 Transformer로
트리를 아래에서 위로 훑으며 ast_nodes.py의 노드(Layer, PrimSpec, Property, Expr ...)로 바꾼다.
메서드 이름 = 문법 규칙(또는 '-> 별명') 이름이다.

문법은 메타데이터를 'IDENT = 값' 하나로 일반화해 두었다. references / variants /
variantSets / subLayers / defaultPrim / customData처럼 뜻이 있는 항목은 여기서 골라내고,
값의 모양이 틀리면 P001로 보고한 뒤 그 항목만 무시한다.
"""
from dataclasses import dataclass

from lark import Token, Transformer, v_args

from .ast_nodes import (Call, Layer, Literal, Member, Name, PrimSpec, Property,
                        Reference, VariantSetSpec, VariantSpec)
from .diagnostics import Diagnostics, Loc


@dataclass
class AssetLiteral(Literal):
    """@asset@ 뒤에 <경로>가 붙을 수 있는 asset 값 (references 용)."""
    target: str | None = None
    target_loc: Loc | None = None


@dataclass
class Meta:
    """( ... ) 메타데이터 블록: [(키 토큰, 값)]"""
    entries: list


@v_args(meta=True)
class ASTBuilder(Transformer):
    def __init__(self, filename: str, diags: Diagnostics):
        super().__init__()
        self.file = filename
        self.diags = diags

    def _loc(self, x) -> Loc:
        """토큰이나 트리 meta의 위치를 Loc으로."""
        return Loc(self.file, x.line, x.column)

    def _bad(self, msg, loc):
        self.diags.error("P001", msg, loc)

    # ---------------- 값(식) ----------------
    def number(self, meta, ch):
        t = ch[0]
        return Literal("float" if isinstance(t.value, float) else "int", t.value, self._loc(t))

    def string(self, meta, ch):
        return Literal("string", ch[0].value, self._loc(ch[0]))

    def meta_ident(self, meta, ch):
        return Literal("string", ch[0].value, self._loc(ch[0]))

    def path(self, meta, ch):
        return Literal("path", ch[0].value, self._loc(ch[0]))

    def true(self, meta, ch):
        return Literal("bool", True, self._loc(ch[0]))

    def false(self, meta, ch):
        return Literal("bool", False, self._loc(ch[0]))

    def asset_ref(self, meta, ch):
        a = ch[0]
        target = ch[1] if len(ch) > 1 else None
        return AssetLiteral("asset", a.value, self._loc(a),
                            target.value if target else None, self._loc(target) if target else None)

    def tuple(self, meta, ch):
        return Literal("tuple", [plain(x) for x in ch], self._loc(meta))

    def list(self, meta, ch):
        return Literal("list", list(ch), self._loc(meta))

    def call(self, meta, ch):
        return Call(ch[0].value, [plain(x) for x in ch[1:]], self._loc(ch[0]))

    def member(self, meta, ch):
        return Member(ch[0].value, ch[1].value, self._loc(ch[0]))

    def name(self, meta, ch):
        return Name(ch[0].value, self._loc(ch[0]))

    def dict(self, meta, ch):
        return Literal("dict", {k: v for k, v in ch}, self._loc(meta))

    def dict_entry(self, meta, ch):
        return (ch[-2].value, ch[-1])     # [타입 이름] 키 = 값

    # ---------------- 메타데이터 ----------------
    def meta_entry(self, meta, ch):
        return (ch[0], ch[1])

    def prim_meta_entry(self, meta, ch):
        return (ch[-2], ch[-1])           # [listop] 키 = 값  (listop은 무시)

    def layer_meta(self, meta, ch):
        return Meta(list(ch))

    prim_meta = layer_meta
    attr_meta = layer_meta

    # ---------------- 속성 ----------------
    def type_name(self, meta, ch):
        suffix = "[]" if len(ch) > 1 else ""
        return (ch[0].value + suffix, self._loc(ch[0]))

    def attribute(self, meta, ch):
        (type_name, tloc), name, *rest = ch
        value, attr_meta = None, None
        for x in rest:
            if isinstance(x, Meta):
                attr_meta = x
            else:
                value = x
        if isinstance(value, AssetLiteral) and value.target is not None:
            self._bad(f"unexpected prim path <{value.target}> after asset value", value.target_loc)
        prop = Property(type_name, name.value, plain(value) if value is not None else None, tloc)
        if attr_meta:
            for key, v in attr_meta.entries:
                if key.value == "customData" and v.kind == "dict":
                    for k, lit in v.value.items():
                        prop.custom_data[k] = lit.value
        return prop

    def relationship(self, meta, ch):
        kw, name, *rest = ch
        value = rest[0] if rest else None
        return Property("rel", name.value, plain(value) if value is not None else None, self._loc(kw), is_rel=True)

    def property(self, meta, ch):
        *quals, prop = ch
        if not prop.is_rel:
            prop.uniform = "uniform" in quals
            prop.custom = "custom" in quals
        return prop

    def qualifier(self, meta, ch):
        return ch[0].value

    def specifier(self, meta, ch):
        return ch[0]

    def listop(self, meta, ch):
        return ch[0]

    def array_suffix(self, meta, ch):
        return "[]"

    # ---------------- 구조 ----------------
    def body(self, meta, ch):
        return list(ch)

    def variant(self, meta, ch):
        name, items = ch
        v = VariantSpec(name.value, self._loc(name))
        fill(v, items)
        return v

    def variant_set(self, meta, ch):
        kw, name, *variants = ch
        vs = VariantSetSpec(name.value, self._loc(kw))
        vs.variants = list(variants)
        return vs

    def prim(self, meta, ch):
        spec, *rest = ch
        type_name = None
        if rest[0].type == "IDENT":
            type_name = rest.pop(0).value
        name = rest.pop(0)
        prim_meta = rest.pop(0) if isinstance(rest[0], Meta) else None
        items = rest.pop(0)
        p = PrimSpec(spec.value, type_name, name.value, self._loc(spec))
        if prim_meta:
            self._apply_prim_meta(p, prim_meta)
        fill(p, items)
        return p

    def _apply_prim_meta(self, p: PrimSpec, m: Meta):
        for key, v in m.entries:
            if key.value == "references":
                items = v.value if v.kind == "list" else [v]
                for a in items:
                    if isinstance(a, AssetLiteral):
                        p.references.append(Reference(a.value, a.target, a.loc))
                    else:
                        self._bad("expected asset path like @./file.usda@", a.loc)
            elif key.value == "variants":
                if v.kind != "dict":
                    self._bad("expected { set = \"variant\" } after 'variants ='", v.loc)
                    continue
                for set_name, lit in v.value.items():
                    if lit.kind == "string":
                        p.variant_selections[set_name] = (lit.value, lit.loc)
                    else:
                        self._bad("expected variant name in quotes", lit.loc)
            elif key.value == "variantSets":
                items = v.value if v.kind == "list" else [v]
                for n in items:
                    if isinstance(n, Literal) and n.kind == "string":
                        p.variant_set_names.append(n.value)
                    else:
                        self._bad("expected variant set name in quotes", n.loc)

    def start(self, meta, ch):
        layer = Layer(self.file)
        for x in ch:
            if isinstance(x, Meta):
                self._apply_layer_meta(layer, x)
            else:
                layer.prims.append(x)
        return layer

    def _apply_layer_meta(self, layer: Layer, m: Meta):
        for key, v in m.entries:
            if key.value == "subLayers":
                if v.kind != "list":
                    self._bad("expected [ @./file.usda@, ... ] after 'subLayers ='", v.loc)
                    continue
                for a in v.value:
                    if isinstance(a, AssetLiteral):
                        layer.sublayers.append((a.value, a.loc))
                    else:
                        self._bad("expected asset path like @./file.usda@", a.loc)
            elif key.value == "defaultPrim":
                if v.kind == "string":
                    layer.default_prim = v.value
                else:
                    self._bad("expected string after 'defaultPrim ='", v.loc)


def plain(x):
    """AssetLiteral → 보통 Literal (AST 바깥으로 Lark 전용 정보가 새지 않게)."""
    if isinstance(x, AssetLiteral):
        return Literal("asset", x.value, x.loc)
    if isinstance(x, Literal) and x.kind in ("list", "tuple"):
        return Literal(x.kind, [plain(i) for i in x.value], x.loc)
    return x


def fill(node, items):
    """body 안의 항목을 종류별로 나눠 담는다."""
    for it in items:
        if isinstance(it, PrimSpec):
            node.children.append(it)
        elif isinstance(it, VariantSetSpec):
            node.variant_sets.append(it)
        else:
            node.properties.append(it)


def build_ast(tree, filename: str, diags: Diagnostics) -> Layer:
    return ASTBuilder(filename, diags).transform(tree)

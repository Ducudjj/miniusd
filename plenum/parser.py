"""2단계: 구문 분석 (Parser)

토큰 목록을 받아 문법에 맞는지 검사하고 AST(ast_nodes.py)를 만든다.
재귀 하강(recursive descent) 방식: 문법 규칙 하나 = 메서드 하나.
문법 전체는 docs/grammar.md 참고.

오류 복구 두 가지:
  1) 패닉 모드: 잘못된 줄을 만나면 오류를 기록하고, 다음 줄의 문장 시작
     토큰(def, over, 타입 이름 등)이나 '}'까지 건너뛴 뒤 계속 읽는다.
  2) 구 단위(phrase-level) 복구: 파일 끝까지 '}'가 없으면 오류를 기록하고
     '}'가 있었던 것처럼 처리한다.
"""
from .ast_nodes import (Call, Layer, Literal, Member, Name, PrimSpec, Property,
                        Reference, VariantSetSpec, VariantSpec)
from .diagnostics import Diagnostics
from .lexer import Token, tokenize

STMT_START_KW = {"def", "over", "class", "variantSet", "rel", "uniform", "custom"}


class ParseError(Exception):
    pass


class Parser:
    def __init__(self, tokens: list[Token], filename: str, diags: Diagnostics):
        self.toks = tokens
        self.i = 0
        self.file = filename
        self.diags = diags

    # --- 토큰 도우미 ---
    @property
    def cur(self) -> Token:
        return self.toks[self.i]

    def look(self, k=1) -> Token:
        return self.toks[min(self.i + k, len(self.toks) - 1)]

    def at(self, kind, value=None) -> bool:
        t = self.cur
        return t.kind == kind and (value is None or t.value == value)

    def at_punct(self, ch):
        return self.at("PUNCT", ch)

    def next(self) -> Token:
        t = self.cur
        if t.kind != "EOF":
            self.i += 1
        return t

    def expect(self, kind, value=None, what=None) -> Token:
        if self.at(kind, value):
            return self.next()
        want = what or (f"'{value}'" if value else kind.lower())
        self.fail(f"expected {want}, got {self.describe(self.cur)}")

    def fail(self, msg, tok=None):
        tok = tok or self.cur
        self.diags.error("P001", msg, tok.loc)
        raise ParseError()

    @staticmethod
    def describe(t: Token):
        if t.kind == "EOF":
            return "end of file"
        if t.kind == "PUNCT":
            return f"'{t.value}'"
        return f"{t.kind.lower()} '{t.value}'"

    def sync(self, err_line):
        """패닉 모드 복구: 다음 문장 시작점까지 건너뛴다."""
        while not self.at("EOF"):
            t = self.cur
            if t.kind == "PUNCT" and t.value == "}":
                return
            if t.loc.line > err_line and (
                    (t.kind == "KW" and t.value in STMT_START_KW) or t.kind == "IDENT"):
                return
            self.next()

    # --- layer := [layer_meta] { prim } ---
    def parse_layer(self) -> Layer:
        layer = Layer(self.file)
        if self.at_punct("("):
            try:
                self.parse_layer_meta(layer)
            except ParseError:
                self.sync(self.cur.loc.line)
        while not self.at("EOF"):
            if self.at("KW") and self.cur.value in ("def", "over", "class"):
                err_line = self.cur.loc.line
                try:
                    layer.prims.append(self.parse_prim())
                except ParseError:
                    self.sync(err_line)
                    if self.at_punct("}"):
                        self.next()   # 최상위에 남은 '}'는 버림
            else:
                t = self.cur
                self.diags.error("P001", f"expected 'def', 'over' or 'class', got {self.describe(t)}", t.loc)
                self.next()
                self.sync(t.loc.line)
        return layer

    def parse_layer_meta(self, layer: Layer):
        self.expect("PUNCT", "(")
        while not self.at_punct(")"):
            if self.at("EOF"):
                self.fail("expected ')' to close layer metadata")
            key = self.expect("IDENT", what="metadata name")
            self.expect("PUNCT", "=")
            if key.value == "subLayers":
                self.expect("PUNCT", "[")
                while not self.at_punct("]"):
                    a = self.expect("ASSET", what="asset path like @./file.usda@")
                    layer.sublayers.append((a.value, a.loc))
                    if self.at_punct(","):
                        self.next()
                self.next()
            elif key.value == "defaultPrim":
                layer.default_prim = self.expect("STRING").value
            else:
                self.parse_meta_value()   # doc 등은 읽고 무시
            self.skip_separators()
        self.next()

    # --- prim := ('def'|'over'|'class') [TYPE] STRING [prim_meta] '{' { item } '}' ---
    def parse_prim(self) -> PrimSpec:
        spec_tok = self.next()
        type_name = None
        if self.at("IDENT"):
            type_name = self.next().value
        name = self.expect("STRING", what="prim name in quotes").value
        prim = PrimSpec(spec_tok.value, type_name, name, spec_tok.loc)
        if self.at_punct("("):
            self.parse_prim_meta(prim)
        self.expect("PUNCT", "{")
        self.parse_body(prim, f'prim "{name}"', spec_tok)
        return prim

    def parse_body(self, node, label, open_tok):
        """'{' 다음부터 짝이 맞는 '}'까지. node는 PrimSpec 또는 VariantSpec."""
        while not self.at_punct("}"):
            if self.at("EOF"):
                # 구 단위 복구: 빠진 '}'를 넣은 것으로 간주
                self.diags.error("P002", f"expected '}}' to close {label} (opened at line {open_tok.loc.line})",
                                 self.cur.loc)
                return
            err_line = self.cur.loc.line
            try:
                self.parse_item(node)
            except ParseError:
                self.sync(err_line)
        self.next()

    def parse_item(self, node):
        t = self.cur
        if t.kind == "KW" and t.value in ("def", "over", "class"):
            node.children.append(self.parse_prim())
        elif t.kind == "KW" and t.value == "variantSet":
            node.variant_sets.append(self.parse_variant_set())
        elif t.kind == "KW" and t.value == "rel":
            node.properties.append(self.parse_rel())
        elif t.kind == "KW" and t.value in ("uniform", "custom"):
            self.next()
            if self.at("KW") and self.cur.value in ("uniform", "custom"):
                self.next()    # 'custom uniform double x'처럼 둘 다 쓴 경우
            if self.at("KW", "rel"):
                node.properties.append(self.parse_rel())
            else:
                p = self.parse_attribute()
                p.uniform = t.value == "uniform"
                p.custom = t.value == "custom"
                node.properties.append(p)
        elif t.kind == "IDENT":
            node.properties.append(self.parse_attribute())
        else:
            self.fail(f"unexpected {self.describe(t)} in prim body")

    # --- prim_meta := '(' { [listop] IDENT '=' value } ')' ---
    def parse_prim_meta(self, prim: PrimSpec):
        self.expect("PUNCT", "(")
        while not self.at_punct(")"):
            if self.at("EOF"):
                self.fail("expected ')' to close prim metadata")
            if self.at("KW") and self.cur.value in ("prepend", "append", "add", "delete"):
                self.next()
            key = self.expect("IDENT", what="metadata name")
            self.expect("PUNCT", "=")
            if key.value == "references":
                prim.references.extend(self.parse_references())
            elif key.value == "variants":
                prim.variant_selections.update(self.parse_variant_selections())
            elif key.value == "variantSets":
                v = self.parse_meta_value()
                names = v.value if v.kind == "list" else [v]
                prim.variant_set_names.extend(n.value for n in names)
            else:
                self.parse_meta_value()
            self.skip_separators()
        self.next()

    def parse_references(self):
        def one():
            a = self.expect("ASSET", what="asset path like @./file.usda@")
            path = self.next().value if self.at("PATH") else None
            return Reference(a.value, path, a.loc)
        if self.at_punct("["):
            self.next()
            refs = []
            while not self.at_punct("]"):
                refs.append(one())
                if self.at_punct(","):
                    self.next()
            self.next()
            return refs
        return [one()]

    def parse_variant_selections(self):
        """variants = { string spec = "cpu" }  또는 슬라이드 형식 { size = "large" }"""
        self.expect("PUNCT", "{")
        sel = {}
        while not self.at_punct("}"):
            if self.at("IDENT") and self.look().kind == "IDENT":
                self.next()   # 'string' 타입 이름
            key = self.expect("IDENT", what="variant set name")
            self.expect("PUNCT", "=")
            val = self.expect("STRING", what="variant name in quotes")
            sel[key.value] = (val.value, val.loc)
            self.skip_separators()
        self.next()
        return sel

    def parse_meta_value(self):
        """메타데이터 값 (dict 포함). 대부분 읽고 버리지만 customData는 사용."""
        if self.at_punct("{"):
            self.next()
            d = {}
            while not self.at_punct("}"):
                if self.at("EOF"):
                    self.fail("expected '}' to close dictionary")
                if self.at("IDENT") and self.look().kind == "IDENT":
                    self.next()
                key = self.expect("IDENT", what="dictionary key")
                self.expect("PUNCT", "=")
                d[key.value] = self.parse_meta_value()
                self.skip_separators()
            self.next()
            return Literal("dict", d, self.cur.loc)
        if self.at("ASSET"):
            a = self.next()
            if self.at("PATH"):
                self.next()
            return Literal("asset", a.value, a.loc)
        if self.at("IDENT"):
            t = self.next()
            return Literal("string", t.value, t.loc)
        return self.parse_expr()

    def skip_separators(self):
        while self.at_punct(",") or self.at_punct(";"):
            self.next()

    # --- variant_set := 'variantSet' STRING '=' '{' { STRING '{' { item } '}' } '}' ---
    def parse_variant_set(self) -> VariantSetSpec:
        kw = self.next()
        name = self.expect("STRING", what="variant set name").value
        vs = VariantSetSpec(name, kw.loc)
        self.expect("PUNCT", "=")
        self.expect("PUNCT", "{")
        while not self.at_punct("}"):
            if self.at("EOF"):
                self.diags.error("P002", f"expected '}}' to close variantSet \"{name}\"", self.cur.loc)
                return vs
            vt = self.expect("STRING", what="variant name in quotes")
            v = VariantSpec(vt.value, vt.loc)
            open_tok = self.expect("PUNCT", "{")
            self.parse_body(v, f'variant "{vt.value}"', open_tok)
            vs.variants.append(v)
        self.next()
        return vs

    # --- attribute := TYPE IDENT ['=' expr] [attr_meta] ---
    def parse_attribute(self) -> Property:
        ttok = self.expect("IDENT", what="type name")
        type_name = ttok.value
        if self.at_punct("[") and self.look().kind == "PUNCT" and self.look().value == "]":
            self.next(); self.next()
            type_name += "[]"
        name = self.expect("IDENT", what="attribute name")
        value = None
        if self.at_punct("="):
            self.next()
            value = self.parse_expr()
        prop = Property(type_name, name.value, value, ttok.loc)
        if self.at_punct("("):
            self.parse_attr_meta(prop)
        return prop

    def parse_attr_meta(self, prop: Property):
        self.expect("PUNCT", "(")
        while not self.at_punct(")"):
            if self.at("EOF"):
                self.fail("expected ')' to close attribute metadata")
            key = self.expect("IDENT", what="metadata name")
            self.expect("PUNCT", "=")
            v = self.parse_meta_value()
            if key.value == "customData" and v.kind == "dict":
                for k, lit in v.value.items():
                    prop.custom_data[k] = lit.value
            self.skip_separators()
        self.next()

    # --- relationship := 'rel' IDENT ['=' PATH | '[' PATH,... ']'] ---
    def parse_rel(self) -> Property:
        kw = self.next()
        name = self.expect("IDENT", what="relationship name")
        value = None
        if self.at_punct("="):
            self.next()
            if self.at_punct("["):
                value = self.parse_expr()
            else:
                p = self.expect("PATH", what="target path like </A/B>")
                value = Literal("path", p.value, p.loc)
        return Property("rel", name.value, value, kw.loc, is_rel=True)

    # --- expr := literal | IDENT '(' args ')' | IDENT '.' IDENT | IDENT ---
    def parse_expr(self):
        t = self.cur
        if t.kind == "INT":
            self.next(); return Literal("int", t.value, t.loc)
        if t.kind == "FLOAT":
            self.next(); return Literal("float", t.value, t.loc)
        if t.kind == "STRING":
            self.next(); return Literal("string", t.value, t.loc)
        if t.kind == "PATH":
            self.next(); return Literal("path", t.value, t.loc)
        if t.kind == "ASSET":
            self.next(); return Literal("asset", t.value, t.loc)
        if t.kind == "KW" and t.value in ("true", "false"):
            self.next(); return Literal("bool", t.value == "true", t.loc)
        if t.kind == "PUNCT" and t.value in "([":
            close = ")" if t.value == "(" else "]"
            self.next()
            items = []
            while not self.at_punct(close):
                if self.at("EOF"):
                    self.fail(f"expected '{close}'")
                items.append(self.parse_expr())
                if self.at_punct(","):
                    self.next()
                elif not self.at_punct(close):
                    self.fail(f"expected ',' or '{close}', got {self.describe(self.cur)}")
            self.next()
            return Literal("tuple" if close == ")" else "list", items, t.loc)
        if t.kind == "IDENT":
            self.next()
            if self.at_punct("("):            # 함수 호출 (Plenum 확장)
                self.next()
                args = []
                while not self.at_punct(")"):
                    if self.at("EOF"):
                        self.fail("expected ')' to close function call")
                    args.append(self.parse_expr())
                    if self.at_punct(","):
                        self.next()
                    elif not self.at_punct(")"):
                        self.fail(f"expected ',' or ')', got {self.describe(self.cur)}")
                self.next()
                return Call(t.value, args, t.loc)
            if self.at_punct("."):            # children.draw
                self.next()
                attr = self.expect("IDENT", what="attribute name after '.'")
                return Member(t.value, attr.value, t.loc)
            return Name(t.value, t.loc)
        self.fail(f"expected value, got {self.describe(t)}")


def parse(text: str, filename: str, diags: Diagnostics) -> Layer:
    tokens = tokenize(text, filename, diags)
    return Parser(tokens, filename, diags).parse_layer()

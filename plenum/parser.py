"""2단계: 구문 분석 (Parser)

토큰 목록을 받아 문법에 맞는지 검사하고 AST(ast_nodes.py)를 만든다.
재귀 하강(recursive descent) 방식: 문법 규칙 하나 = 메서드 하나.
문법 전체는 docs/grammar.md 참고.

이 버전은 composition(subLayers, references, variantSet)을 지원하지 않는다.
그런 문법을 만나면 조용히 무시하지 않고 E120 오류로 알려준 뒤 건너뛴다.
(composition이 들어간 버전은 feature/composition 브랜치에 있다)

오류 복구 두 가지:
  1) 패닉 모드: 잘못된 줄을 만나면 오류를 기록하고, 다음 줄의 문장 시작
     토큰(def, over, 타입 이름 등)이나 '}'까지 건너뛴 뒤 계속 읽는다.
  2) 구 단위(phrase-level) 복구: 파일 끝까지 '}'가 없으면 오류를 기록하고
     '}'가 있었던 것처럼 처리한다.
"""
from .ast_nodes import Call, Layer, Literal, Member, Name, PrimSpec, Property
from .diagnostics import Diagnostics
from .lexer import Token, tokenize

STMT_START_KW = {"def", "over", "class", "variantSet", "rel", "uniform", "custom"}
COMPOSITION_META = {"subLayers", "references", "payload", "inherits", "specializes",
                    "variants", "variantSets"}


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

    def unsupported(self, tok, what):
        self.diags.error("E120", f"{what} is a composition feature, which this version does not support",
                         tok.loc)

    # --- layer := [layer_meta] { prim } ---
    def parse_layer(self) -> Layer:
        layer = Layer(self.file)
        if self.at_punct("("):
            try:
                self.parse_meta_block(layer)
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
                self.diags.error("P001", f"expected 'def' or 'over', got {self.describe(t)}", t.loc)
                self.next()
                self.sync(t.loc.line)
        return layer

    # --- meta_block := '(' { [listop] IDENT '=' meta_value } ')' ---
    def parse_meta_block(self, layer=None):
        """레이어 메타데이터와 prim 메타데이터 공통. layer가 있으면 defaultPrim을 기록."""
        self.expect("PUNCT", "(")
        while not self.at_punct(")"):
            if self.at("EOF"):
                self.fail("expected ')' to close metadata")
            if self.at("KW") and self.cur.value in ("prepend", "append", "add", "delete"):
                self.next()
            key = self.expect("IDENT", what="metadata name")
            self.expect("PUNCT", "=")
            value = self.parse_meta_value()
            if key.value in COMPOSITION_META:
                self.unsupported(key, f"'{key.value}'")
            elif key.value == "defaultPrim" and layer is not None:
                layer.default_prim = value.value
            self.skip_separators()
        self.next()

    # --- prim := ('def'|'over') [TYPE] STRING [meta_block] '{' { item } '}' ---
    def parse_prim(self) -> PrimSpec:
        spec_tok = self.next()
        if spec_tok.value == "class":
            self.unsupported(spec_tok, "'class'")
        type_name = None
        if self.at("IDENT"):
            type_name = self.next().value
        name = self.expect("STRING", what="prim name in quotes").value
        prim = PrimSpec(spec_tok.value, type_name, name, spec_tok.loc)
        if self.at_punct("("):
            self.parse_meta_block()
        self.expect("PUNCT", "{")
        self.parse_body(prim, f'prim "{name}"', spec_tok)
        return prim

    def parse_body(self, prim, label, open_tok):
        """'{' 다음부터 짝이 맞는 '}'까지."""
        while not self.at_punct("}"):
            if self.at("EOF"):
                # 구 단위 복구: 빠진 '}'를 넣은 것으로 간주
                self.diags.error("P002", f"expected '}}' to close {label} (opened at line {open_tok.loc.line})",
                                 self.cur.loc)
                return
            err_line = self.cur.loc.line
            try:
                self.parse_item(prim)
            except ParseError:
                self.sync(err_line)
        self.next()

    def parse_item(self, prim):
        t = self.cur
        if t.kind == "KW" and t.value in ("def", "over", "class"):
            prim.children.append(self.parse_prim())
        elif t.kind == "KW" and t.value == "variantSet":
            self.unsupported(t, "'variantSet'")
            self.skip_variant_set()
        elif t.kind == "KW" and t.value == "rel":
            prim.properties.append(self.parse_rel())
        elif t.kind == "KW" and t.value in ("uniform", "custom"):
            self.next()
            if self.at("KW") and self.cur.value in ("uniform", "custom"):
                self.next()    # 'custom uniform double x'처럼 둘 다 쓴 경우
            if self.at("KW", "rel"):
                prim.properties.append(self.parse_rel())
            else:
                p = self.parse_attribute()
                p.uniform = t.value == "uniform"
                p.custom = t.value == "custom"
                prim.properties.append(p)
        elif t.kind == "IDENT":
            prim.properties.append(self.parse_attribute())
        else:
            self.fail(f"unexpected {self.describe(t)} in prim body")

    def skip_variant_set(self):
        """지원하지 않는 variantSet 블록을 중괄호 짝을 맞춰 통째로 건너뛴다."""
        while not self.at("EOF") and not self.at_punct("{"):
            self.next()
        depth = 0
        while not self.at("EOF"):
            t = self.next()
            if t.kind == "PUNCT" and t.value == "{":
                depth += 1
            elif t.kind == "PUNCT" and t.value == "}":
                depth -= 1
                if depth == 0:
                    return

    def parse_meta_value(self):
        """메타데이터 값 (dict 포함). customData의 unit만 실제로 쓴다."""
        if self.at_punct("{"):
            self.next()
            d = {}
            while not self.at_punct("}"):
                if self.at("EOF"):
                    self.fail("expected '}' to close dictionary")
                if self.at("IDENT") and self.look().kind == "IDENT":
                    self.next()   # 'string unit = ...'의 타입 이름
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

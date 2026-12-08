"""2단계: 구문 분석 (Parser) - 재귀 하강 (recursive descent) + 오류 복구

문법 규칙 하나마다 함수가 하나 있고, 함수들이 서로를(자기 자신도) 부르며 파스 트리를 만든다.
문법 전체는 docs/grammar.md에 있다.

    parse_tree()      start      := [layer_meta] { prim }
    prim()            prim       := ('def'|'over'|'class') [TYPE] STRING [prim_meta] body
    body()            body       := '{' { prim | variant_set | property } '}'
    variant_set()     variant_set:= 'variantSet' STRING '=' '{' { STRING body } '}'
    prop()            property   := ['custom'] (attribute | relationship)
    attribute()       attribute  := TYPE NAME ['=' expr] [attr_meta]
    relationship()    relationship := 'rel' NAME ['=' (PATH | list)]
    expr()            expr       := NAME '(' args ')' | NAME '.' NAME | NAME | literal
    literal()         literal    := NUMBER | STRING | PATH | true | false | ASSET [PATH] | list
    meta_block()      (...)      := '(' { NAME '=' meta_value [',' | ';'] } ')'

파스 트리(Tree)는 문법 규칙 모양 그대로다: 노드 이름 = 규칙 이름, 자식 = 그 규칙이 읽은 토큰과 하위 규칙.
괄호·쉼표 같은 기호 토큰은 트리에 넣지 않는다. ast_builder.py가 이 트리를 AST로 바꾼다.

오류 복구 두 가지 (한 번 실행으로 오류를 최대한 많이 보여 주기 위해):
  1) 패닉 모드 (SYN001): 문장 하나를 읽다 틀리면 ParseError를 던진다. 가장 가까운 '항목 목록'
     (파일 맨 위, 또는 { } 본문)이 받아서 오류를 기록하고, 반쯤 읽은 그 문장은 버린다.
     토큰은 다음 줄의 문장 시작(def, over, 타입 이름 등)이나 '}'까지 건너뛴다.
  2) 구 단위(phrase-level) 복구 (SYN002): 파일 끝까지 '}'가 없으면 오류를 기록하고
     '}'가 있었던 것처럼 블록을 닫는다. 열린 블록마다 하나씩.
"""
from dataclasses import dataclass

from .diagnostics import Diagnostics, Loc
from .lexer import KEYWORDS, PUNCT, Token

STMT_START = {"DEF", "OVER", "CLASS", "VARIANTSET", "REL", "CUSTOM", "IDENT"}
PRIM_START = {"DEF", "OVER", "CLASS"}
SYMBOL = {name: ch for ch, name in PUNCT.items()}         # 'LBRACE' -> '{'
TOP_ITEM = "'def', 'over' or 'class'"
BODY_ITEM = "a prim, variantSet, property or '}'"


@dataclass
class Tree:
    data: str        # 문법 규칙 이름: prim, body, attribute, call ...
    children: list   # Tree 또는 Token
    meta: Token      # 이 규칙의 첫 토큰 (줄·열)

    def pretty(self) -> str:
        """들여쓰기로 중첩을 보여 준다. 토큰 하나만 가진 노드는 '이름<탭>값' 한 줄."""
        lines = []

        def walk(t, level):
            pad = "  " * level
            if len(t.children) == 1 and not isinstance(t.children[0], Tree):
                lines.append(f"{pad}{t.data}\t{t.children[0]}")
                return
            lines.append(f"{pad}{t.data}")
            for c in t.children:
                if isinstance(c, Tree):
                    walk(c, level + 1)
                else:
                    lines.append(f"{pad}  {c}")

        walk(self, 0)
        return "\n".join(lines)


class ParseError(Exception):
    def __init__(self, message, index):
        super().__init__(message)
        self.message = message
        self.index = index           # 틀린 토큰의 위치


class Parser:
    def __init__(self, tokens: list[Token], filename: str, diags: Diagnostics, text: str = ""):
        lines = text.split("\n")
        eof = Token("$END", "", len(lines), len(lines[-1]) + 1, len(text), len(text))
        self.toks = [*tokens, eof]
        self.file = filename
        self.diags = diags
        self.i = 0
        self.last_fail = None

    # ---------------- 토큰 다루기 ----------------
    @property
    def cur(self) -> Token:
        return self.toks[self.i]

    def at(self, kind) -> bool:
        return self.cur.type == kind

    def next(self) -> Token:
        t = self.cur
        if t.type != "$END":
            self.i += 1
        return t

    def expect(self, kind, what) -> Token:
        if self.at(kind):
            return self.next()
        self.fail(what)

    def fail(self, what):
        raise ParseError(f"expected {what}, got {describe(self.cur)}", self.i)

    def loc(self, tok) -> Loc:
        return Loc(self.file, tok.line, tok.column)

    # ---------------- 오류 복구 ----------------
    def recover(self, e: ParseError):
        """패닉 모드. 같은 토큰에서 두 번 틀리면 그 토큰을 조용히 버린다 (무한 반복 방지)."""
        if e.index == self.last_fail:
            self.i = min(e.index + 1, len(self.toks) - 1)
            return
        self.last_fail = e.index
        self.diags.error("SYN001", e.message, self.loc(self.toks[e.index]))
        self.i = self.sync(e.index)

    def sync(self, i) -> int:
        """다음 줄의 문장 시작이나 본문을 닫는 '}'까지 토큰을 건너뛴다.

        틀린 줄 안에서 열고 닫은 { }(예: customData = {...})의 '}'는 본문의 끝이 아니므로 지나간다.
        """
        err_line = self.toks[i].line
        depth = 0                            # 틀린 줄 안에서 열린 '{' 개수
        while self.toks[i].type != "$END":
            t = self.toks[i]
            if t.line > err_line and t.type in STMT_START:
                return i
            if t.type == "LBRACE" and t.line == err_line:
                depth += 1
            elif t.type == "RBRACE":
                if depth == 0 or t.line > err_line:
                    return i
                depth -= 1
            i += 1
        return i

    def unclosed(self, label):
        """구 단위 복구: 파일이 끝났는데 블록이 열려 있다. 닫힌 것으로 치고 계속한다."""
        self.diags.error("SYN002", f"expected '}}' to close {label}", self.loc(self.cur))

    # ---------------- 파일, 항목 목록 ----------------
    def parse_tree(self) -> Tree:
        first = self.cur
        items = []
        if self.at("LPAR"):
            try:
                items.append(self.meta_block("layer_meta", "meta_entry"))
            except ParseError as e:
                self.recover(e)
        self.items(items, top=True)
        return Tree("start", items, first)

    def items(self, out, top):
        """파일 맨 위(top) 또는 { } 본문의 항목들. 항목 하나가 틀리면 여기서 복구한다."""
        while not self.at("$END") and not (self.at("RBRACE") and not top):
            try:
                out.append(self.item(top))
            except ParseError as e:
                self.recover(e)

    def item(self, top):
        if self.cur.type in PRIM_START:
            return self.prim()
        if top:
            self.fail(TOP_ITEM)
        if self.at("VARIANTSET"):
            return self.variant_set()
        if self.cur.type in ("CUSTOM", "REL", "IDENT"):
            return self.prop()
        self.fail(BODY_ITEM)

    # ---------------- prim, 본문, variant ----------------
    def prim(self) -> Tree:
        spec = self.next()
        ch = [Tree("specifier", [spec], spec)]
        if self.at("IDENT"):
            ch.append(self.next())                         # 타입 이름 (over에서는 생략 가능)
            name = self.expect("STRING", "string")
        else:
            name = self.expect("STRING", "string or name")
        ch.append(name)
        if self.at("LPAR"):
            ch.append(self.meta_block("prim_meta", "prim_meta_entry"))
            self.expect_brace("'{'")
        else:
            self.expect_brace("'{' or '('")
        ch.append(self.body(f'prim "{name.value}" (opened at line {spec.line})'))
        return Tree("prim", ch, spec)

    def expect_brace(self, what):
        if not self.at("LBRACE"):
            self.fail(what)

    def body(self, label=None) -> Tree:
        lb = self.expect("LBRACE", "'{'")
        items = []
        self.items(items, top=False)
        if self.at("RBRACE"):
            self.next()
        else:
            self.unclosed(label or f"block (opened at line {lb.line})")
        return Tree("body", items, lb)

    def variant_set(self) -> Tree:
        kw = self.next()
        name = self.expect("STRING", "string")
        self.expect("EQUAL", "'='")
        self.expect("LBRACE", "'{'")
        ch = [kw, name]
        while not self.at("RBRACE"):
            if self.at("$END"):
                self.unclosed(f'variantSet "{name.value}" (opened at line {kw.line})')
                return Tree("variant_set", ch, kw)
            vname = self.expect("STRING", "'}' or string")
            self.expect_brace("'{'")
            ch.append(Tree("variant", [vname, self.body(f'variant "{vname.value}" (opened at line {self.cur.line})')],
                           vname))
        self.next()
        return Tree("variant_set", ch, kw)

    # ---------------- 속성 ----------------
    def prop(self) -> Tree:
        first = self.cur
        ch = [self.next()] if self.at("CUSTOM") else []
        if self.at("REL"):
            ch.append(self.relationship())
        elif self.at("IDENT"):
            ch.append(self.attribute())
        else:
            self.fail("name or 'rel'")
        return Tree("property", ch, first)

    def attribute(self) -> Tree:
        type_tok = self.next()
        ch = [type_tok, self.expect("IDENT", "name")]
        if self.at("EQUAL"):
            self.next()
            ch.append(self.expr())
        if self.at("LPAR"):
            ch.append(self.meta_block("attr_meta", "meta_entry"))
        return Tree("attribute", ch, type_tok)

    def relationship(self) -> Tree:
        kw = self.next()
        ch = [kw, self.expect("IDENT", "name")]
        if self.at("EQUAL"):
            self.next()
            if self.at("PATH"):
                p = self.next()
                ch.append(Tree("path", [p], p))
            elif self.at("LSQB"):
                ch.append(self.list_())
            else:
                self.fail("'[' or prim path like </A/B>")
        return Tree("relationship", ch, kw)

    # ---------------- 값(식) ----------------
    def expr(self) -> Tree:
        t = self.cur
        if t.type != "IDENT":
            return self.literal()
        self.next()
        if self.at("LPAR"):                               # 함수 호출 (Plenum 확장)
            self.next()
            return Tree("call", [t, *self.args("RPAR")], t)
        if self.at("DOT"):                                # children.draw
            self.next()
            return Tree("member", [t, self.expect("IDENT", "name")], t)
        return Tree("name", [t], t)                       # 같은 prim의 다른 속성

    def literal(self) -> Tree:
        t = self.cur
        simple = {"NUMBER": "number", "STRING": "string", "PATH": "path", "TRUE": "true", "FALSE": "false"}
        if t.type in simple:
            self.next()
            return Tree(simple[t.type], [t], t)
        if t.type == "ASSET":                             # @./rack.usda@ 또는 @./rack.usda@</Rack>
            self.next()
            ch = [t, self.next()] if self.at("PATH") else [t]
            return Tree("asset_ref", ch, t)
        if t.type == "LSQB":
            return self.list_()
        self.fail("value")

    def list_(self) -> Tree:
        lb = self.next()
        return Tree("list", self.args("RSQB"), lb)

    def args(self, close) -> list:
        """식 목록. 여는 괄호 다음부터 close까지 (끝의 쉼표 하나는 허용)."""
        items = []
        while not self.at(close):
            items.append(self.expr())
            if self.at("COMMA"):
                self.next()
            elif not self.at(close):
                self.fail(f"'{SYMBOL[close]}' or ','")
        self.next()
        return items

    # ---------------- 메타데이터 ----------------
    def meta_block(self, rule, entry_rule) -> Tree:
        """( 이름 = 값 ... ). 값의 뜻(references, variants ...)은 ast_builder.py가 본다."""
        lp = self.next()
        entries = []
        while not self.at("RPAR"):
            key = self.expect("IDENT", "')' or name")
            self.expect("EQUAL", "'='")
            entries.append(Tree(entry_rule, [key, self.meta_value()], key))
            self.skip_separators()
        self.next()
        return Tree(rule, entries, lp)

    def meta_value(self):
        if self.at("LBRACE"):
            return self.dict_()
        if self.at("IDENT"):                              # defaultPrim = DC 처럼 따옴표 없는 이름
            t = self.next()
            return Tree("meta_ident", [t], t)
        return self.literal()

    def dict_(self) -> Tree:
        """{ string unit = "W" } 또는 { spec = "gpu" }"""
        lb = self.next()
        entries = []
        while not self.at("RBRACE"):
            if self.at("$END"):
                self.unclosed(f"dictionary (opened at line {lb.line})")
                return Tree("dict", entries, lb)
            ch = [self.expect("IDENT", "'}' or name")]
            if self.at("IDENT"):                          # 앞의 것은 타입 이름
                ch.append(self.next())
            self.expect("EQUAL", "'='")
            ch.append(self.meta_value())
            entries.append(Tree("dict_entry", ch, ch[0]))
            self.skip_separators()
        self.next()
        return Tree("dict", entries, lb)

    def skip_separators(self):
        while self.at("COMMA") or self.at("SEMICOLON"):
            self.next()


def describe(t: Token) -> str:
    if t.type == "$END":
        return "end of file"
    if t.type in SYMBOL:
        return f"'{t.value}'"
    if t.type in KEYWORDS.values():
        return f"kw '{t.value}'"
    if t.type == "NUMBER":
        return f"{'float' if isinstance(t.value, float) else 'int'} '{t.value}'"
    return f"{t.type.lower()} '{t.value}'"

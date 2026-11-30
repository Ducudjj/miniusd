"""1단계: 어휘 분석 (Lexer)

입력 문자열을 토큰 목록으로 바꾼다. 각 토큰은 줄·열 번호를 기억한다.

    int slot = 1          ->  IDENT(int) IDENT(slot) '=' INT(1)
    @./rack.usda@         ->  ASSET(./rack.usda)
    </DC/Room1/A1>        ->  PATH(/DC/Room1/A1)

'#'부터 줄 끝까지는 주석이다. (첫 줄의 '#usda 1.0' 헤더도 주석처럼 버린다.)
오류(닫히지 않은 문자열 등)를 만나면 기록하고 다음 문자부터 계속 읽는다.
"""
from dataclasses import dataclass

from .diagnostics import Diagnostics, Loc

KEYWORDS = {"def", "over", "class", "rel", "uniform", "custom",
            "variantSet", "true", "false", "prepend", "append", "add", "delete"}
PUNCT = set("(){}[]=,.;")


@dataclass
class Token:
    kind: str      # IDENT, KW, INT, FLOAT, STRING, ASSET, PATH, PUNCT, EOF
    value: object  # 변환된 값: INT(42)의 42는 숫자, STRING("A1")의 A1은 따옴표 없는 문자열
    loc: Loc
    text: str = ""  # 소스에 적힌 원래 글자 그대로: "A1", 1.50, @./a.usda@

    def __repr__(self):
        if self.kind == "PUNCT":
            return f"'{self.value}'"
        if self.kind == "EOF":
            return "EOF"
        return f"{self.kind}({self.value})"


class Lexer:
    def __init__(self, text: str, filename: str, diags: Diagnostics):
        self.text = text
        self.file = filename
        self.diags = diags
        self.pos = 0
        self.line = 1
        self.col = 1

    # --- 문자 단위 도우미 ---
    def peek(self, k=0):
        i = self.pos + k
        return self.text[i] if i < len(self.text) else ""

    def advance(self):
        ch = self.text[self.pos]
        self.pos += 1
        if ch == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def loc(self):
        return Loc(self.file, self.line, self.col)

    # --- 메인 루프 ---
    def tokenize(self) -> list[Token]:
        tokens = []
        while self.pos < len(self.text):
            start, count = self.pos, len(tokens)
            self.read_one(tokens)
            if len(tokens) > count:                       # 토큰이 하나 생겼으면 원래 글자를 기록
                tokens[-1].text = self.text[start:self.pos]
        tokens.append(Token("EOF", None, self.loc()))
        return tokens

    def read_one(self, tokens):
        """첫 글자를 보고 종류를 정해 토큰 하나(또는 공백·주석)를 읽는다."""
        ch = self.peek()
        if ch in " \t\r\n":
            self.advance()
        elif ch == "#":                       # 주석: 줄 끝까지 버림
            while self.peek() not in ("", "\n"):
                self.advance()
        elif ch == '"' or ch == "'":
            tok = self.read_string()
            if tok:
                tokens.append(tok)
        elif ch == "@":
            tok = self.read_delimited("@", "@", "ASSET", "L004", "asset path")
            if tok:
                tokens.append(tok)
        elif ch == "<":
            tok = self.read_delimited("<", ">", "PATH", "L003", "prim path")
            if tok:
                tokens.append(tok)
        elif ch.isdigit() or (ch in "-+." and self.peek(1).isdigit()):
            tokens.append(self.read_number())
        elif ch.isalpha() or ch == "_":
            tokens.append(self.read_ident())
        elif ch in PUNCT:
            loc = self.loc()
            tokens.append(Token("PUNCT", self.advance(), loc))
        else:
            loc = self.loc()
            self.diags.error("L002", f"unexpected character {ch!r}", loc)
            self.advance()

    def read_string(self):
        loc = self.loc()
        if self.peek() == '"' and self.peek(1) == '"' and self.peek(2) == '"':
            return self.read_triple_string(loc)     # usdcat이 쓰는 doc = """..."""
        quote = self.advance()
        chars = []
        while True:
            ch = self.peek()
            if ch == "" or ch == "\n":
                # 복구: 줄 끝에서 문자열이 끝난 것으로 보고 토큰을 만든다
                # (토큰을 버리면 parser가 엉뚱한 오류를 연달아 내기 때문)
                self.diags.error("L001", "unterminated string literal", loc)
                return Token("STRING", "".join(chars), loc)
            self.advance()
            if ch == quote:
                return Token("STRING", "".join(chars), loc)
            if ch == "\\" and self.peek():
                esc = self.advance()
                chars.append({"n": "\n", "t": "\t"}.get(esc, esc))
            else:
                chars.append(ch)

    def read_triple_string(self, loc):
        for _ in range(3):
            self.advance()
        start = self.pos
        while self.pos < len(self.text):
            if self.text.startswith('"""', self.pos):
                value = self.text[start:self.pos]
                for _ in range(3):
                    self.advance()
                return Token("STRING", value, loc)
            self.advance()
        self.diags.error("L001", "unterminated triple-quoted string", loc)
        return Token("STRING", self.text[start:], loc)

    def read_delimited(self, open_ch, close_ch, kind, code, what):
        loc = self.loc()
        self.advance()  # 여는 문자
        chars = []
        while True:
            ch = self.peek()
            if ch == "" or ch == "\n":
                self.diags.error(code, f"unterminated {what}", loc)
                return None
            self.advance()
            if ch == close_ch:
                return Token(kind, "".join(chars), loc)
            chars.append(ch)

    def read_number(self):
        loc = self.loc()
        start = self.pos
        if self.peek() in "+-":
            self.advance()
        is_float = False
        while self.peek().isdigit() or self.peek() == ".":
            if self.peek() == ".":
                is_float = True
            self.advance()
        # 주의: peek()는 파일 끝에서 ""를 돌려주는데, "" in "eE"는 True이므로 튜플로 비교한다
        if self.peek() in ("e", "E") and (self.peek(1).isdigit() or self.peek(1) in ("+", "-")):
            is_float = True
            self.advance()
            if self.peek() in ("+", "-"):
                self.advance()
            while self.peek().isdigit():
                self.advance()
        text = self.text[start:self.pos]
        try:
            return Token("FLOAT", float(text), loc) if is_float else Token("INT", int(text), loc)
        except ValueError:
            self.diags.error("L005", f"malformed number '{text}'", loc)
            return Token("INT", 0, loc)

    def read_ident(self):
        """식별자. USD 이름공간 표기(xformOp:translate, check:power)도 하나의 토큰."""
        loc = self.loc()
        start = self.pos
        while True:
            ch = self.peek()
            if ch.isalnum() or ch == "_" or (ch == ":" and (self.peek(1).isalpha() or self.peek(1) == "_")):
                self.advance()
            else:
                break
        text = self.text[start:self.pos]
        return Token("KW" if text in KEYWORDS else "IDENT", text, loc)


def tokenize(text, filename, diags):
    return Lexer(text, filename, diags).tokenize()

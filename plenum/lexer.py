"""1단계: 어휘 분석 (Lexer) - 글자를 하나씩 읽어 토큰으로 자른다

첫 글자를 보고 어떤 토큰인지 정한 뒤, 그 토큰이 끝날 때까지 읽는다.

    첫 글자          토큰        예
    공백             (버림)
    #                (버림)      # 주석, '#usda 1.0' 헤더
    글자, _          IDENT / 키워드   slot, check:power, def
    숫자, + - .      NUMBER      42, 1.5, -3, 1e-3
    " '              STRING      "com5", 'x', \"\"\"긴 문서\"\"\"
    @                ASSET       @./rack.usda@
    <                PATH        </DC/Room1/A1>
    ( ) { } [ ] = , ; .   기호

오류를 만나도 멈추지 않고 기록한 뒤 계속 읽는다:
    LEX001 닫히지 않은 문자열   → 줄 끝에서 끝난 것으로 보고 토큰은 살린다
                                 (토큰을 버리면 parser가 엉뚱한 오류를 연달아 내기 때문)
    LEX002 알 수 없는 문자      → 그 글자를 버린다
    LEX003 닫히지 않은 경로 <   → 토큰을 버린다
    LEX004 닫히지 않은 asset @ → 토큰을 버린다
    LEX005 잘못된 숫자 (1.2.3)  → 0으로 바꿔 토큰은 살린다

    int slot = 1          ->  IDENT(int) IDENT(slot) EQUAL INT(1)
    @./rack.usda@         ->  ASSET(./rack.usda)
    </DC/Room1/A1>        ->  PATH(/DC/Room1/A1)

결과는 두 가지 모양으로 쓴다.
  lex()     : Token 목록 (parser에 넣는다)
  display() : 출력용 목록 + EOF (--phase lex)
"""
from dataclasses import dataclass

from .diagnostics import Diagnostics, Loc

KEYWORDS = {"def": "DEF", "over": "OVER", "class": "CLASS", "rel": "REL", "custom": "CUSTOM",
            "variantSet": "VARIANTSET", "true": "TRUE", "false": "FALSE"}
PUNCT = {"(": "LPAR", ")": "RPAR", "{": "LBRACE", "}": "RBRACE", "[": "LSQB", "]": "RSQB",
         "=": "EQUAL", ",": "COMMA", ";": "SEMICOLON", ".": "DOT"}


@dataclass
class Token:
    type: str        # IDENT, NUMBER, STRING, ASSET, PATH, 키워드(DEF ...), 기호(LBRACE ...), $END
    value: object    # 변환된 값: 따옴표를 벗긴 문자열, int/float 숫자 ...
    line: int
    column: int
    start: int = 0   # 소스에서의 위치 (원래 글자를 출력할 때 쓴다)
    end: int = 0

    def __str__(self):
        return str(self.value)


@dataclass
class TokenView:
    """--phase lex 출력용 한 줄."""
    kind: str        # IDENT, KW, INT, FLOAT, STRING, ASSET, PATH, PUNCT, EOF
    text: str        # 소스에 적힌 글자 그대로
    loc: Loc


def is_ident_start(ch: str) -> bool:
    return ch == "_" or (ch.isalnum() and not ch.isdecimal())     # 글자 (숫자로는 시작 못 함)


def is_ident_char(ch: str) -> bool:
    return ch == "_" or ch.isalnum()


class Lexer:
    def __init__(self, text: str, filename: str, diags: Diagnostics):
        self.text = text
        self.file = filename
        self.diags = diags
        self.pos = 0
        self.line = 1
        self.col = 1

    def peek(self, k=0) -> str:
        i = self.pos + k
        return self.text[i] if i < len(self.text) else ""

    def advance(self):
        if self.text[self.pos] == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        self.pos += 1

    def run(self) -> list[Token]:
        out = []
        while self.pos < len(self.text):
            tok = self.read_one()
            if tok is not None:
                out.append(tok)
        return out

    def read_one(self) -> Token | None:
        """토큰 하나를 읽는다. 공백·주석·버린 오류 토큰이면 None."""
        ch = self.peek()
        line, col, start = self.line, self.col, self.pos
        loc = Loc(self.file, line, col)
        if ch.isspace():
            while self.peek().isspace():
                self.advance()
            return None
        if ch == "#":
            while self.peek() not in ("", "\n"):
                self.advance()
            return None
        if is_ident_start(ch):
            kind, value = self.read_ident()
        elif self.starts_number():
            kind, value = "NUMBER", self.read_number(loc)
        elif ch in "\"'":
            kind, value = "STRING", self.read_string(loc)
        elif ch in "@<":
            kind, value = self.read_delimited(ch, loc)
            if kind is None:
                return None
        elif ch in PUNCT:
            self.advance()
            kind, value = PUNCT[ch], ch
        else:
            self.advance()
            self.diags.error("LEX002", f"unexpected character '{ch}'", loc)
            return None
        return Token(kind, value, line, col, start, self.pos)

    def read_ident(self):
        """이름. ':' 뒤에 이름이 이어지면 한 토큰 (check:power)."""
        start = self.pos
        self.advance()
        while True:
            while is_ident_char(self.peek()):
                self.advance()
            if self.peek() == ":" and is_ident_start(self.peek(1)):
                self.advance()
                continue
            break
        word = self.text[start:self.pos]
        return KEYWORDS.get(word, "IDENT"), word

    def starts_number(self) -> bool:
        """숫자, 부호 다음 숫자, 점 다음 숫자: 1  -3  .5  -.5"""
        k = 1 if self.peek() in ("+", "-") else 0
        if self.peek(k) == ".":
            k += 1
        return self.peek(k).isdecimal()

    def read_number(self, loc):
        """[+-] 숫자와 점을 넉넉하게 읽고(1.2.3 포함), 지수(e-3)는 숫자가 이어질 때만."""
        start = self.pos
        if self.peek() in "+-":
            self.advance()
        while self.peek().isdecimal() or self.peek() == ".":
            self.advance()
        if self.peek() in ("e", "E"):       # 주의: 파일 끝에서 peek()는 ""이고 "" in "eE"는 True
            k = 2 if self.peek(1) in ("+", "-") else 1
            if self.peek(k).isdecimal():
                for _ in range(k):
                    self.advance()
                while self.peek().isdecimal():
                    self.advance()
        raw = self.text[start:self.pos]
        try:
            return float(raw) if any(c in raw for c in ".eE") else int(raw)
        except ValueError:
            self.diags.error("LEX005", f"malformed number '{raw}'", loc)
            return 0

    def read_string(self, loc) -> str:
        if self.text.startswith('"""', self.pos):          # usdcat이 쓰는 doc = """여러 줄"""
            end = self.text.find('"""', self.pos + 3)
            if end < 0:
                self.diags.error("LEX001", "unterminated triple-quoted string", loc)
                body, stop = self.text[self.pos + 3:], len(self.text)
            else:
                body, stop = self.text[self.pos + 3:end], end + 3
            while self.pos < stop:
                self.advance()
            return body
        quote = self.peek()
        self.advance()
        chars = []
        while True:
            ch = self.peek()
            if ch == "\\" and self.peek(1) not in ("", "\n"):
                chars.append({"n": "\n", "t": "\t"}.get(self.peek(1), self.peek(1)))
                self.advance()
                self.advance()
            elif ch in ("", "\n", "\\"):
                self.diags.error("LEX001", "unterminated string literal", loc)
                return "".join(chars)
            elif ch == quote:
                self.advance()
                return "".join(chars)
            else:
                chars.append(ch)
                self.advance()

    def read_delimited(self, open_ch, loc):
        """@asset@ 또는 <경로>. 닫는 글자가 줄 안에 없으면 오류 후 토큰을 버린다."""
        close_ch, kind = ("@", "ASSET") if open_ch == "@" else (">", "PATH")
        self.advance()
        start = self.pos
        while self.peek() not in ("", "\n", close_ch):
            self.advance()
        if self.peek() != close_ch:
            if kind == "ASSET":
                self.diags.error("LEX004", "unterminated asset path", loc)
            else:
                self.diags.error("LEX003", "unterminated prim path", loc)
            return None, None
        value = self.text[start:self.pos]
        self.advance()
        return kind, value


def lex(text: str, filename: str, diags: Diagnostics) -> list[Token]:
    return Lexer(text, filename, diags).run()


def display(tokens: list[Token], text: str, filename: str) -> list[TokenView]:
    """토큰 → 출력용 목록 (끝에 EOF 하나)."""
    out = []
    for t in tokens:
        if t.type == "NUMBER":
            kind = "FLOAT" if isinstance(t.value, float) else "INT"
        elif t.type in ("IDENT", "STRING", "ASSET", "PATH"):
            kind = t.type
        elif t.type in KEYWORDS.values():
            kind = "KW"
        else:
            kind = "PUNCT"
        out.append(TokenView(kind, text[t.start:t.end], Loc(filename, t.line, t.column)))
    lines = text.split("\n")
    out.append(TokenView("EOF", "", Loc(filename, len(lines), len(lines[-1]) + 1)))
    return out


def format_tokens(tokens: list[TokenView]) -> str:
    """한 줄에 토큰 하나: 줄:열  종류  글자"""
    return "\n".join(f"{t.loc.line}:{t.loc.col}".ljust(8) + f" {t.kind:<7} {t.text}".rstrip() for t in tokens)

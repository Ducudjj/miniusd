"""1단계: 어휘 분석 (Lexer) - Lark의 basic lexer 사용

토큰 규칙은 grammar.lark의 터미널 정의에 있다. 여기서는 Lark.lex()가 잘라 준
토큰을 한 번 훑으면서 다음 일을 한다.

  1) 값 변환: STRING은 따옴표를 벗기고 이스케이프를 풀고, ASSET/PATH는 @ @ / < >를 벗기고,
     NUMBER는 int 또는 float로 바꾼다.
  2) 오류 기록 (멈추지 않고 계속 읽는다):
       L001 닫히지 않은 문자열   → 줄 끝에서 끝난 것으로 보고 토큰은 살린다
            (토큰을 버리면 parser가 엉뚱한 오류를 연달아 내기 때문)
       L002 알 수 없는 문자      → BAD_CHAR 토큰을 버린다
       L003 닫히지 않은 경로 <   → 토큰을 버린다
       L004 닫히지 않은 asset @ → 토큰을 버린다
       L005 잘못된 숫자 (1.2.3)  → 0으로 바꿔 토큰은 살린다

    int slot = 1          ->  IDENT(int) IDENT(slot) '=' INT(1)
    @./rack.usda@         ->  ASSET(./rack.usda)
    </DC/Room1/A1>        ->  PATH(/DC/Room1/A1)

결과는 두 가지 모양으로 쓸 수 있다.
  lex()      : Lark Token 목록 (parser에 그대로 넣는다)
  tokenize() : 사람이 읽기 좋은 Token 목록 + EOF (emit tokens, 테스트)
"""
from dataclasses import dataclass

from lark import Token as LarkToken

from .diagnostics import Diagnostics, Loc
from .grammar import get_lark, is_keyword, string_terminals

SKIP = {"WS", "COMMENT"}


@dataclass
class Token:
    kind: str      # IDENT, KW, INT, FLOAT, STRING, ASSET, PATH, PUNCT, EOF
    value: object
    loc: Loc

    def __repr__(self):
        if self.kind == "PUNCT":
            return f"'{self.value}'"
        if self.kind == "EOF":
            return "EOF"
        return f"{self.kind}({self.value})"


def lex(text: str, filename: str, diags: Diagnostics) -> list[LarkToken]:
    out = []
    for t in get_lark().lex(text, dont_ignore=True):
        if t.type in SKIP:
            continue
        loc = Loc(filename, t.line, t.column)
        raw = str(t)
        if t.type == "BAD_CHAR":
            diags.error("L002", f"unexpected character '{raw}'", loc)
            continue
        if t.type == "STRING":
            value = decode_string(raw, loc, diags)
        elif t.type == "ASSET":
            if len(raw) < 2 or not raw.endswith("@"):
                diags.error("L004", "unterminated asset path", loc)
                continue
            value = raw[1:-1]
        elif t.type == "PATH":
            if not raw.endswith(">"):
                diags.error("L003", "unterminated prim path", loc)
                continue
            value = raw[1:-1]
        elif t.type == "NUMBER":
            value = decode_number(raw, loc, diags)
        else:
            value = raw
        out.append(LarkToken.new_borrow_pos(t.type, value, t))
    return out


def decode_string(raw: str, loc: Loc, diags: Diagnostics) -> str:
    if raw.startswith('"""'):                       # usdcat이 쓰는 doc = """..."""
        if len(raw) >= 6 and raw.endswith('"""'):
            return raw[3:-3]
        diags.error("L001", "unterminated triple-quoted string", loc)
        return raw[3:]
    quote = raw[0]
    closed = len(raw) >= 2 and raw.endswith(quote) and not _escaped_end(raw)
    if not closed:
        diags.error("L001", "unterminated string literal", loc)
    body = raw[1:-1] if closed else raw[1:]
    chars, i = [], 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            i += 1
            chars.append({"n": "\n", "t": "\t"}.get(body[i], body[i]))
        else:
            chars.append(ch)
        i += 1
    return "".join(chars)


def _escaped_end(raw: str) -> bool:
    """'"abc\\"'처럼 마지막 따옴표가 이스케이프된 것인지 (= 닫히지 않음)."""
    n = 0
    i = len(raw) - 2
    while i > 0 and raw[i] == "\\":
        n += 1
        i -= 1
    return n % 2 == 1


def decode_number(raw: str, loc: Loc, diags: Diagnostics):
    try:
        if "." in raw or "e" in raw or "E" in raw:
            return float(raw)
        return int(raw)
    except ValueError:
        diags.error("L005", f"malformed number '{raw}'", loc)
        return 0


def display(tokens: list[LarkToken], text: str, filename: str) -> list[Token]:
    """Lark 토큰 → 사람이 읽는 Token (끝에 EOF 하나)."""
    out = []
    for t in tokens:
        loc = Loc(filename, t.line, t.column)
        if t.type == "NUMBER":
            kind = "FLOAT" if isinstance(t.value, float) else "INT"
        elif t.type in ("IDENT", "STRING", "ASSET", "PATH"):
            kind = t.type
        elif is_keyword(t.type):
            kind = "KW"
        elif t.type in string_terminals():
            kind = "PUNCT"
        else:
            kind = t.type
        out.append(Token(kind, t.value, loc))
    lines = text.split("\n")
    out.append(Token("EOF", None, Loc(filename, len(lines), len(lines[-1]) + 1)))
    return out


def tokenize(text: str, filename: str, diags: Diagnostics) -> list[Token]:
    return display(lex(text, filename, diags), text, filename)

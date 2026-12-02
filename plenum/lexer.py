"""1단계: 어휘 분석 (Lexer) - Lark의 basic lexer 사용

토큰 규칙은 grammar.lark의 터미널 정의에 있다. 여기서는 Lark.lex()가 잘라 준
토큰을 한 번 훑으면서 다음 일을 한다.

  1) 값 변환: STRING은 따옴표를 벗기고 이스케이프를 풀고, ASSET/PATH는 @ @ / < >를 벗기고,
     NUMBER는 int 또는 float로 바꾼다.
  2) 오류 기록 (멈추지 않고 계속 읽는다):
       LEX001 닫히지 않은 문자열   → 줄 끝에서 끝난 것으로 보고 토큰은 살린다
            (토큰을 버리면 parser가 엉뚱한 오류를 연달아 내기 때문)
       LEX002 알 수 없는 문자      → BAD_CHAR 토큰을 버린다
       LEX003 닫히지 않은 경로 <   → 토큰을 버린다
       LEX004 닫히지 않은 asset @ → 토큰을 버린다
       LEX005 잘못된 숫자 (1.2.3)  → 0으로 바꿔 토큰은 살린다

    int slot = 1          ->  IDENT(int) IDENT(slot) '=' INT(1)
    @./rack.usda@         ->  ASSET(./rack.usda)
    </DC/Room1/A1>        ->  PATH(/DC/Room1/A1)

결과는 두 가지 모양으로 쓴다.
  lex()     : Lark Token 목록 (parser에 그대로 넣는다)
  display() : 출력용 Token 목록 + EOF (--phase lex)
"""
from dataclasses import dataclass

from lark import Token as LarkToken

from .diagnostics import Diagnostics, Loc
from .grammar import get_lark, is_keyword

SKIP = {"WS", "COMMENT"}


@dataclass
class Token:
    kind: str      # IDENT, KW, INT, FLOAT, STRING, ASSET, PATH, PUNCT, EOF
    text: str      # 소스에 적힌 글자 그대로
    loc: Loc


def lex(text: str, filename: str, diags: Diagnostics) -> list[LarkToken]:
    out = []
    for t in get_lark().lex(text, dont_ignore=True):
        if t.type in SKIP:
            continue
        loc = Loc(filename, t.line, t.column)
        raw = str(t)
        if t.type == "BAD_CHAR":
            diags.error("LEX002", f"unexpected character '{raw}'", loc)
            continue
        if t.type == "STRING":
            value = decode_string(raw, loc, diags)
        elif t.type == "ASSET":
            if len(raw) < 2 or not raw.endswith("@"):
                diags.error("LEX004", "unterminated asset path", loc)
                continue
            value = raw[1:-1]
        elif t.type == "PATH":
            if not raw.endswith(">"):
                diags.error("LEX003", "unterminated prim path", loc)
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
        diags.error("LEX001", "unterminated triple-quoted string", loc)
        return raw[3:]
    quote = raw[0]
    closed = len(raw) >= 2 and raw.endswith(quote) and not _escaped_end(raw)
    if not closed:
        diags.error("LEX001", "unterminated string literal", loc)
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
        diags.error("LEX005", f"malformed number '{raw}'", loc)
        return 0


def display(tokens: list[LarkToken], text: str, filename: str) -> list[Token]:
    """Lark 토큰 → 출력용 Token (끝에 EOF 하나)."""
    out = []
    for t in tokens:
        if t.type == "NUMBER":
            kind = "FLOAT" if isinstance(t.value, float) else "INT"
        elif t.type in ("IDENT", "STRING", "ASSET", "PATH"):
            kind = t.type
        elif is_keyword(t.type):
            kind = "KW"
        else:
            kind = "PUNCT"
        out.append(Token(kind, text[t.start_pos:t.end_pos], Loc(filename, t.line, t.column)))
    lines = text.split("\n")
    out.append(Token("EOF", "", Loc(filename, len(lines), len(lines[-1]) + 1)))
    return out


def format_tokens(tokens: list[Token]) -> str:
    """한 줄에 토큰 하나: 줄:열  종류  글자"""
    return "\n".join(f"{t.loc.line}:{t.loc.col}".ljust(8) + f" {t.kind:<7} {t.text}".rstrip() for t in tokens)

"""2단계: 구문 분석 (Parser) - Lark LALR(1) 파서 + 오류 복구

문법은 grammar.lark에 있다. Lark의 LALR 파서가 토큰을 받아 파스 트리를 만들고,
ast_builder.py가 그 트리를 AST로 바꾼다.

Lark는 오류를 만나면 예외를 던지고 멈춘다. 한 번 실행으로 오류를 최대한 많이 보여주기 위해
Lark의 '대화형 파서(interactive parser)'로 토큰을 하나씩 직접 넣으면서 오류 복구를 한다.

오류 복구 두 가지:
  1) 패닉 모드 (P001): 오류를 기록하고
       - 파서 스택을 '문장 경계'까지 되감는다. 문장 경계 = 'def'를 받을 수 있는 상태,
         즉 파일 맨 위나 { ... } 본문 안에서 다음 항목이 시작될 수 있는 자리.
         그 위에 쌓여 있던 '반쯤 읽은 문장'은 버린다.
       - 토큰은 다음 줄의 문장 시작 토큰(def, over, 타입 이름 등)이나 '}'까지 건너뛴다.
  2) 구 단위(phrase-level) 복구 (P002): 파일 끝까지 '}'가 없으면 오류를 기록하고
     '}'가 있었던 것처럼 넣어 준다. 열린 블록마다 하나씩.
"""
from lark import Token as LarkToken
from lark import Tree
from lark.exceptions import UnexpectedToken
from lark.parsers.lalr_analysis import Shift

from .ast_builder import build_ast
from .ast_nodes import Layer
from .diagnostics import Diagnostics, Loc
from .grammar import get_lark, is_keyword, string_terminals, terminal_for
from .lexer import lex

STMT_START = {"DEF", "OVER", "CLASS", "VARIANTSET", "REL", "UNIFORM", "CUSTOM", "IDENT"}
VALUE_START = {"NUMBER", "STRING", "ASSET", "PATH", "LSQB"}

TERM_NAMES = {
    "IDENT": "name", "STRING": "string", "NUMBER": "number",
    "ASSET": "asset path like @./file.usda@", "PATH": "prim path like </A/B>",
    "$END": "end of file",
}
ORDER = ["LBRACE", "RBRACE", "LPAR", "RPAR", "LSQB", "RSQB", "EQUAL", "COMMA", "DOT",
         "DEF", "OVER", "CLASS", "STRING", "IDENT", "ASSET", "PATH", "NUMBER", "$END"]


class Parser:
    def __init__(self, tokens: list[LarkToken], filename: str, diags: Diagnostics, text: str = ""):
        self.toks = tokens
        self.file = filename
        self.diags = diags
        self.text = text
        self.rbrace = terminal_for("}")

    # ---------------- 전체 흐름 ----------------
    def parse_tree(self) -> Tree:
        ip = get_lark().parse_interactive("")
        states = ip.parser_state.parse_conf.parse_table.states
        self.ip, self.states = ip, states
        i, last_fail = 0, None
        n = len(self.toks)
        while i < n:
            tok = self.toks[i]
            try:
                ip.feed_token(tok)
                i += 1
            except UnexpectedToken as e:
                if last_fail == i:
                    i += 1               # 같은 토큰에서 두 번 실패: 조용히 버리고 진행 (무한 반복 방지)
                    continue
                last_fail = i
                self.report(tok, e.expected)
                self.unwind()
                i = self.sync(i)
        return self.finish()

    def finish(self) -> Tree:
        """파일 끝: 닫히지 않은 블록마다 P002 후 '}'를 넣는다."""
        eof = self.eof_token()
        reported_eof = False
        for _ in range(10_000):
            try:
                return self.ip.feed_eof(eof)
            except UnexpectedToken as e:
                if self.rbrace in self.ip.accepts():
                    label = self.open_block_label()
                    self.diags.error("P002", f"expected '}}' to close {label}", self.loc(eof))
                    self.ip.feed_token(LarkToken.new_borrow_pos(self.rbrace, "}", eof))
                elif not reported_eof:
                    reported_eof = True
                    self.report(eof, e.expected)
                    self.unwind()
                else:
                    break
        return Tree("start", [])

    # ---------------- 오류 복구 ----------------
    def shifts_def(self, state) -> bool:
        act = self.states[state].get("DEF")
        return act is not None and act[0] is Shift

    def unwind(self):
        """반쯤 읽은 문장을 버리고, 다음 항목을 받을 수 있는 상태까지 스택을 되감는다.

        먼저 '여기서 def가 온다면?'을 복사본으로 시험해 본다. 성공하면 스택 위의 문장은
        사실 완성된 것이므로(예: int x = 1 다음에 엉뚱한 토큰) 버리지 않고 끝까지 줄여(reduce) 둔다.
        """
        ps = self.ip.parser_state
        trial = ps.copy()
        try:
            trial.feed_token(LarkToken("DEF", "def"))
            trial.state_stack.pop()
            trial.value_stack.pop()
            self.ip.parser_state = trial
            return
        except UnexpectedToken:
            pass
        while len(ps.state_stack) > 1 and not self.shifts_def(ps.state_stack[-1]):
            ps.state_stack.pop()
            ps.value_stack.pop()

    def sync(self, i) -> int:
        """패닉 모드: 다음 줄의 문장 시작이나 '}'까지 토큰을 건너뛴다."""
        err_line = self.toks[i].line
        while i < len(self.toks):
            t = self.toks[i]
            if t.type == self.rbrace:
                return i
            if t.line > err_line and t.type in STMT_START:
                return i
            i += 1
        return i

    def open_block_label(self) -> str:
        """값 스택에서 아직 닫히지 않은 가장 안쪽 '{'를 찾아 무엇의 블록인지 말한다."""
        vs = self.ip.parser_state.value_stack
        closed = 0                      # 위에서 이미 짝이 맞은 '}' 개수
        for k in range(len(vs) - 1, -1, -1):
            v = vs[k]
            if is_tok(v, "RBRACE"):
                closed += 1
                continue
            if not is_tok(v, "LBRACE"):
                continue
            if closed:
                closed -= 1
                continue
            before = vs[:k]
            b1 = before[-1] if before else None
            if is_tok(b1, "EQUAL"):
                if len(before) >= 3 and is_tok(before[-3], "VARIANTSET"):
                    return f'variantSet "{before[-2].value}" (opened at line {before[-3].line})'
                return f"dictionary (opened at line {v.line})"
            # prim 머리: specifier [타입] "이름" [(메타데이터)]
            head = before[-4:]
            for j in range(len(head) - 1, -1, -1):
                if isinstance(head[j], Tree) and head[j].data == "specifier":
                    name = next((x.value for x in head[j:] if is_tok(x, "STRING")), "?")
                    return f'prim "{name}" (opened at line {head[j].children[0].line})'
            if is_tok(b1, "STRING"):
                return f'variant "{b1.value}" (opened at line {v.line})'
            return f"block (opened at line {v.line})"
        return "block"

    # ---------------- 메시지 ----------------
    def report(self, tok, expected):
        self.diags.error("P001", f"expected {describe_expected(expected)}, got {describe(tok)}", self.loc(tok))

    def loc(self, tok) -> Loc:
        return Loc(self.file, tok.line or 1, tok.column or 0)

    def eof_token(self) -> LarkToken:
        lines = self.text.split("\n")
        return LarkToken("$END", "", len(self.text), len(lines), len(lines[-1]) + 1)

    # ---------------- 공개 API ----------------
    def parse_layer(self) -> Layer:
        return build_ast(self.parse_tree(), self.file, self.diags)


def is_tok(x, term) -> bool:
    return isinstance(x, LarkToken) and x.type == term


def describe(t: LarkToken) -> str:
    if t.type == "$END":
        return "end of file"
    if t.type in string_terminals() and not is_keyword(t.type):
        return f"'{t.value}'"
    if is_keyword(t.type):
        return f"kw '{t.value}'"
    if t.type == "NUMBER":
        return f"{'float' if isinstance(t.value, float) else 'int'} '{t.value}'"
    return f"{t.type.lower()} '{t.value}'"


def describe_expected(expected) -> str:
    exp = set(expected)
    if VALUE_START <= exp:
        return "value"
    if {"DEF", "OVER", "CLASS"} <= exp:
        if "RBRACE" in exp:
            return "a prim, variantSet, property or '}'"
        return "'def', 'over' or 'class'"
    lits = string_terminals()

    def name(term):
        if term in lits:
            return f"'{lits[term]}'"
        return TERM_NAMES.get(term, term.lower())

    terms = sorted(exp, key=lambda t: (ORDER.index(t) if t in ORDER else len(ORDER), t))
    names = [name(t) for t in terms]
    if len(names) > 5:
        names = names[:5] + ["..."]
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " or " + names[-1]


def parse(text: str, filename: str, diags: Diagnostics) -> Layer:
    return Parser(lex(text, filename, diags), filename, diags, text).parse_layer()

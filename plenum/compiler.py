"""파이프라인 드라이버. 각 단계는 별도 모듈이고, 여기서 순서대로 연결한다.

  --phase lex    1 lexer.py                         토큰 목록
  --phase parse  2 parser.py (+ ast_builder.py)     파스 트리
  --phase sema   3 semantic.py                      심볼 테이블
  --phase ir     4 ir.py                            annotated AST (= IR)

어떤 단계에서 오류가 나오면 그 단계가 끝난 뒤 멈춘다. 문법 오류가 있는 파일로 의미 분석까지 하면
문법 오류 때문에 생긴 엉뚱한 의미 오류가 줄줄이 나오기 때문이다.
입력 파일 자체가 이상한 경우(없음, 텍스트가 아님, 비어 있음)도 오류 코드로 보고한다.
"""
import os

from .ast_builder import build_ast
from .diagnostics import Diagnostics, Loc
from .ir import dump_ir
from .lexer import display, format_tokens, lex
from .parser import Parser
from .semantic import check

PHASES = ("lex", "parse", "sema", "ir")


def read_source(path: str, name: str, diags: Diagnostics) -> str | None:
    """파일을 읽는다. 없거나 텍스트가 아니면 오류를 기록하고 None."""
    start = Loc(name, 1, 1)
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        diags.error("FIL001", f"cannot read file: {e.strerror or e}", start)
        return None
    try:
        text = data.decode("utf-8-sig")        # -sig: 메모장이 붙이는 BOM 제거
    except UnicodeDecodeError as e:
        diags.error("FIL002", f"not a text file (invalid UTF-8 byte at offset {e.start})", start)
        return None
    if "\x00" in text:
        diags.error("FIL002", "not a text file (contains NUL bytes)", start)
        return None
    return text


def run(path: str, phase: str) -> tuple[str, Diagnostics]:
    """FILE을 phase까지 컴파일한다. (출력할 결과, 오류 목록)을 돌려준다. 오류가 있으면 결과는 빈 문자열."""
    name = os.path.basename(path)
    diags = Diagnostics()
    text = read_source(path, name, diags)
    if text is None:
        return "", diags

    tokens = lex(text, name, diags)                                     # 1
    if diags.has_errors():
        return "", diags
    if phase == "lex":
        return format_tokens(display(tokens, text, name)), diags

    try:
        tree = Parser(tokens, name, diags, text).parse_tree()           # 2
        layer = build_ast(tree, name, diags)
        if not diags.has_errors() and not layer.prims:
            diags.error("SYN003", "empty program: there is no prim (def, over or class)", Loc(name, 1, 1))
        if diags.has_errors():
            return "", diags
        if phase == "parse":
            return tree.pretty().rstrip("\n"), diags

        symbols = check(layer, diags)                                   # 3
        if diags.has_errors():
            return "", diags
        if phase == "sema":
            return symbols.dump(), diags
        return dump_ir(layer), diags                                    # 4
    except RecursionError:
        diags.items.clear()
        diags.error("SYN004", "prims are nested too deeply", Loc(name, 1, 1))
        return "", diags

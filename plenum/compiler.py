"""파이프라인 드라이버. 각 단계는 별도 모듈이고, 여기서 순서대로 연결한다.

이 컴파일러의 목표는 IR 생성까지다. 파일 하나를 받아 다음 순서로 처리한다.

  1 lexer (Lark basic lexer)
  2 parser (Lark LALR 파서 → 파스 트리 → Transformer로 AST)
  3 semantic (+심볼 테이블)
  4 ir

문법은 grammar.lark 하나에 모여 있다. IR은 파일 단위 opinion 기록 목록이다(ir.py).
subLayers / references / variant를 하나의 장면으로 합치는 composition과
그 뒤 단계는 이 컴파일러의 범위 밖이다.
"""
from dataclasses import dataclass

from lark import Tree

from .ast_builder import build_ast
from .ast_nodes import Layer
from .diagnostics import Diagnostics
from .ir import IRRecord, dump_ir, lower
from .lexer import Token, display, lex
from .parser import Parser
from .semantic import check


@dataclass
class Result:
    tokens: list[Token]
    tree: Tree               # Lark 파스 트리 (오류 복구 후)
    layer: Layer
    symbols: object          # semantic.check가 돌려주는 심볼 테이블
    ir: list[IRRecord]
    diags: Diagnostics

    def dump(self) -> str:
        return dump_ir(self.ir)


def compile_text(text: str, filename: str = "<input>") -> Result:
    diags = Diagnostics()
    lark_tokens = lex(text, filename, diags)                              # 1
    tree = Parser(lark_tokens, filename, diags, text).parse_tree()        # 2
    layer = build_ast(tree, filename, diags)                              # 2
    symbols = check(layer, diags)                                         # 3
    return Result(display(lark_tokens, text, filename), tree, layer, symbols, lower(layer), diags)  # 4


def compile_file(path: str) -> Result:
    with open(path, encoding="utf-8") as f:
        return compile_text(f.read(), path)

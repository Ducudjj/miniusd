"""파이프라인 드라이버. 각 단계는 별도 모듈이고, 여기서 순서대로 연결한다.

이 컴파일러의 목표는 IR 생성까지다. 파일 하나를 받아 다음 순서로 처리한다.

  1 lexer → 2 parser → 3 semantic(+심볼 테이블) → 4 ir

IR은 파일 단위 opinion 기록 목록이다(ir.py). subLayers / references / variant를
하나의 장면으로 합치는 composition과 그 뒤 단계는 이 컴파일러의 범위 밖이다.
"""
from dataclasses import dataclass

from .ast_nodes import Layer
from .diagnostics import Diagnostics
from .ir import IRRecord, dump_ir, lower
from .lexer import Token, tokenize
from .parser import Parser
from .semantic import check


@dataclass
class Result:
    tokens: list[Token]
    layer: Layer
    symbols: object          # semantic.check가 돌려주는 심볼 테이블
    ir: list[IRRecord]
    diags: Diagnostics

    def dump(self) -> str:
        return dump_ir(self.ir)


def compile_text(text: str, filename: str = "<input>") -> Result:
    diags = Diagnostics()
    tokens = tokenize(text, filename, diags)
    layer = Parser(tokens, filename, diags).parse_layer()
    symbols = check(layer, diags)
    return Result(tokens, layer, symbols, lower(layer), diags)


def compile_file(path: str) -> Result:
    with open(path, encoding="utf-8") as f:
        return compile_text(f.read(), path)

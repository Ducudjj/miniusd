"""전체 파이프라인. 각 단계는 별도 모듈이고, 여기서 순서대로 연결한다.

  lex    1 lexer
  parse  2 parser
  sema   3 semantic(심볼 테이블) → 4 scene(장면 트리) → 5 evaluate(함수 계산) → 6 validate(데이터센터 규칙)
  ir     7 ir(평탄화 + 최적화 패스 2개)

어떤 단계에서 오류가 나오면 그 단계가 끝난 뒤 멈춘다. 문법 오류가 있는 파일로 의미 분석을 하면
문법 오류 때문에 생긴 엉뚱한 오류가 줄줄이 나오기 때문이다.

입력 파일 자체가 이상한 경우(없음, 텍스트가 아님, 비어 있음, 너무 깊은 중첩)도 오류 코드로 보고한다.
컴파일러가 파이썬 오류(traceback)를 내며 죽는 일은 없어야 한다.
"""
import os
from dataclasses import dataclass, field

from .diagnostics import Diagnostics, Loc
from .evaluate import Evaluator
from .ir import build_ir
from .lexer import read_source, tokenize
from .parser import Parser
from .scene import build_scene
from .semantic import check
from .validate import validate

PHASES = ["lex", "parse", "sema", "ir"]


@dataclass
class Compilation:
    """한 파일의 컴파일 결과. 어느 단계까지 갔는지에 따라 뒤쪽 칸은 None일 수 있다."""
    name: str
    diags: Diagnostics = field(default_factory=Diagnostics)
    tokens: list = None
    layer: object = None        # AST
    symbols: object = None      # 심볼 테이블
    stage: object = None        # 장면 트리
    evaluator: object = None
    ir: list = None             # 최적화된 레코드 목록


def compile_file(path, until="ir") -> Compilation:
    c = Compilation(os.path.basename(path))
    text = read_source(path, c.name, c.diags)
    if text is None:
        return c
    try:
        _run(c, text, path, until)
    except RecursionError:
        # 괄호나 prim이 수천 단계로 중첩된 입력: 파이썬 재귀 한도를 넘음
        c.diags.error("P004", "nesting is too deep", Loc(c.name, 1, 1))
    return c


def _run(c, text, path, until):
    d = c.diags
    c.tokens = tokenize(text, c.name, d)                                  # 1
    if until == "lex":
        return
    c.layer = Parser(c.tokens, c.name, d).parse_layer()                   # 2
    if not c.layer.prims and not d.has_errors():
        d.error("P003", "empty program: expected at least one 'def'", c.tokens[-1].loc)
    if d.has_errors() or until == "parse":
        return
    c.symbols = check(c.layer, d)                                         # 3
    if d.has_errors():
        return
    c.stage = build_scene(c.layer)                                        # 4
    c.evaluator = Evaluator(c.stage, d, os.path.dirname(os.path.abspath(path))).run()   # 5
    validate(c.stage, c.evaluator, d)                                     # 6
    if d.has_errors() or until == "sema":
        return
    c.ir = build_ir(c.stage, c.evaluator)                                 # 7

"""Lark 객체 하나를 만들어 lexer·parser가 함께 쓴다.

문법 원본은 grammar.lark 하나뿐이다. 여기서는 그 파일을 읽어
LALR(1) 파서 + basic lexer로 Lark 객체를 만들고, 터미널 이름표를 준비한다.

  - parser="lalr"  : 표 기반 파서라 빠르고, 대화형 파서(interactive parser)로
                     오류 복구를 직접 구현할 수 있다 (parser.py).
  - lexer="basic"  : 문맥과 무관하게 같은 규칙으로 토큰을 자른다. 그래서 파싱 없이
                     Lark.lex()만으로 토큰 목록을 얻을 수 있다 (lexer.py, emit tokens).
"""
from functools import lru_cache

from lark import Lark


@lru_cache(maxsize=None)
def get_lark() -> Lark:
    return Lark.open(
        "grammar.lark",
        rel_to=__file__,
        parser="lalr",
        lexer="basic",
        propagate_positions=True,   # 트리 노드마다 줄·열(meta)을 붙인다
        maybe_placeholders=False,   # 생략된 선택 요소 자리에 None을 넣지 않는다
    )


@lru_cache(maxsize=None)
def string_terminals() -> dict[str, str]:
    """문자열 터미널 이름 -> 글자. 예: {'LBRACE': '{', 'DEF': 'def', ...}"""
    return {t.name: t.pattern.value for t in get_lark().terminals if t.pattern.type == "str"}


def is_keyword(term: str) -> bool:
    v = string_terminals().get(term)
    return bool(v) and v[0].isalpha()


def terminal_for(text: str) -> str:
    """글자 -> 터미널 이름. 예: '}' -> 'RBRACE'"""
    for name, v in string_terminals().items():
        if v == text:
            return name
    raise KeyError(text)

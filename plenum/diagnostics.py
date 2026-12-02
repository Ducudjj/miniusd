"""오류 메시지(Diagnostic)를 모으는 모듈.

각 단계(lexer, parser, semantic)는 오류가 나도 바로 멈추지 않고 여기에 기록한 뒤 계속 진행한다.
그래서 한 단계 안의 오류는 한 번 실행으로 모두 보인다. 단계가 끝났을 때 오류가 있으면
compiler.py가 다음 단계로 넘어가지 않는다.

출력 형식 (한 오류에 한 줄):
    rack.usda:7:13: error[SEM105]: undefined name 'b' in prim /Rack
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Loc:
    """소스 위치: 파일 이름, 줄, 열 (둘 다 1부터 시작)."""
    file: str
    line: int
    col: int

    def __str__(self):
        return f"{self.file}:{self.line}:{self.col}"


@dataclass
class Diagnostic:
    code: str            # 예: "LEX001", "SYN002", "SEM105"
    message: str
    loc: Loc

    def format(self):
        return f"{self.loc}: error[{self.code}]: {self.message}"


class Diagnostics:
    def __init__(self):
        self.items: list[Diagnostic] = []

    def error(self, code, message, loc):
        self.items.append(Diagnostic(code, message, loc))

    def codes(self):
        return [d.code for d in self.items]

    def has_errors(self):
        return bool(self.items)

    def format(self):
        return "\n".join(d.format() for d in self.items)

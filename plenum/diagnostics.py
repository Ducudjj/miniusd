"""오류·경고 메시지(Diagnostic)를 모으는 모듈.

모든 단계(lexer, parser, semantic, composition, evaluation, validation)는
오류가 나도 멈추지 않고 Diagnostics에 기록한 뒤 계속 진행한다.
그래야 한 번 실행으로 오류를 최대한 많이 보여줄 수 있다.
"""
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Loc:
    """소스 위치: 파일, 줄, 열 (1부터 시작)."""
    file: str
    line: int
    col: int = 0

    def __str__(self):
        return f"{self.file}:{self.line}" + (f":{self.col}" if self.col else "")


@dataclass
class Diagnostic:
    code: str            # 예: "E301", "W201", "L001"
    message: str
    loc: Loc | None = None
    severity: str = "error"   # "error" 또는 "warning"
    notes: list = field(default_factory=list)  # 원인 추적용 추가 줄

    def format(self):
        where = f"{self.loc}: " if self.loc else ""
        head = f"{where}{self.severity} {self.code}: {self.message}"
        return "\n".join([head] + [f"    {n}" for n in self.notes])


class Diagnostics:
    def __init__(self):
        self.items: list[Diagnostic] = []

    def error(self, code, message, loc=None, notes=None):
        self.items.append(Diagnostic(code, message, loc, "error", notes or []))

    def warning(self, code, message, loc=None, notes=None):
        self.items.append(Diagnostic(code, message, loc, "warning", notes or []))

    @property
    def errors(self):
        return [d for d in self.items if d.severity == "error"]

    @property
    def warnings(self):
        return [d for d in self.items if d.severity == "warning"]

    def codes(self):
        return [d.code for d in self.items]

    def has_errors(self):
        return bool(self.errors)

    def format(self):
        return "\n".join(d.format() for d in self.items)

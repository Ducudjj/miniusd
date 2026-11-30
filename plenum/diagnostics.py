"""오류·경고 메시지(Diagnostic)를 모으는 모듈.

모든 단계(lexer, parser, semantic, evaluation, validation)는 오류를 발견해도
바로 멈추지 않고 Diagnostics에 기록한다. 그래서 한 번 실행으로 여러 오류를 볼 수 있다.

출력 형식 (수업 데모 체크리스트의 형식 그대로, 오류 하나에 한 줄):
    dc.usda:7:13: error[E206]: <...>.target targets </DC/com9>, which does not exist
코드 목록과 설명은 docs/errors.md에 있다.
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
    code: str            # 예: "E301", "W202", "L001" (목록은 docs/errors.md)
    message: str
    loc: Loc | None = None
    severity: str = "error"   # "error" 또는 "warning"
    notes: list = field(default_factory=list)  # 원인 추적용 추가 줄

    def format(self, explain=False):
        """한 줄 형식. explain=True면 원인 추적 줄(notes)을 아래에 덧붙인다."""
        where = f"{self.loc}: " if self.loc else ""
        head = f"{where}{self.severity}[{self.code}]: {self.message}"
        if not explain:
            return head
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

    def has_errors(self):
        return bool(self.errors)

    def format(self, explain=False):
        """줄 번호 순서로 정렬해서 출력 (lexer 오류가 뒤쪽 줄이어도 위치 순서대로 보이게)."""
        def key(d):
            return (d.loc.file, d.loc.line, d.loc.col) if d.loc else ("", 0, 0)
        return "\n".join(d.format(explain) for d in sorted(self.items, key=key))

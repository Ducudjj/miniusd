"""7단계: IR (중간 표현) 만들기

장면 트리를 '레코드 목록'으로 평탄화하고, 그 위에서 최적화 패스 두 개를 돌린다.

    트리 (scene.py)                       IR (레코드 목록)
    A1                                    PRIM  /A1                 def Xform
     ├─ used = sum(children.draw)   →     ATTR  /A1.used            double 1900   # folded: sum(children.draw)
     └─ com5                              PRIM  /A1/com5            def Xform
         └─ draw = 400                    ATTR  /A1/com5.draw       double 400

트리와 다른 점 (= IR이 하는 일)
  1. 평탄화: 중첩 대신 전체 경로가 붙은 한 줄짜리 레코드. 패스가 한 줄씩 판단하기 쉽다.
  2. 패스 1, 상수 접기 (constant folding): 함수 호출을 계산된 값으로 바꾼다.
     C 컴파일러가 x = 3 * 4 를 x = 12 로 바꾸는 것과 같다. 내장함수가 모두 순수 함수라서 안전하다.
  3. 패스 2, 죽은 레코드 제거 (dead code elimination): 결과에 영향 없는 레코드를 지운다.
       - xformOpOrder에 없는 xformOp:* (USD는 목록에 있는 변환만 적용하므로 써 놓고 안 쓰는 값)
       - 기본값과 같은 값: visibility = "inherited", purpose = "default"
       - 속성도 자식도 없는 over (자식을 지우면 부모가 새로 빌 수 있어서 반복)
"""
from dataclasses import dataclass, replace

from .ast_nodes import Call, Literal, expr_to_str

FALLBACKS = {"visibility": "inherited", "purpose": "default"}


@dataclass
class Record:
    op: str                     # "PRIM" 또는 "ATTR"
    path: str                   # prim 경로
    specifier: str = None       # PRIM: def / over
    type_name: str = None       # PRIM: prim 타입, ATTR: 값 타입
    name: str = None            # ATTR: 속성 이름
    value: object = None        # ATTR: 값 (Literal 또는 Call)
    folded_from: object = None  # ATTR: 상수 접기 전의 함수 호출 (출력 주석용)


def build_ir(stage, ev):
    records = flatten(stage)
    records = constant_folding(records, ev)
    return dead_record_elimination(records)


def flatten(stage):
    out = []
    for prim in stage.walk():
        out.append(Record("PRIM", prim.path, prim.specifier, prim.type_name))
        for name, op in prim.resolved.items():
            out.append(Record("ATTR", prim.path, type_name=op.prop.type_name, name=name, value=op.value))
    return out


def constant_folding(records, ev):
    """IR 단계는 평가에 성공한 프로그램만 오므로, 모든 함수 호출은 이미 값이 계산되어 있다."""
    out = []
    for r in records:
        if r.op == "ATTR" and isinstance(r.value, Call):
            v = ev.get(r.path, r.name).v
            out.append(replace(r, value=to_literal(v, r.type_name, r.value.loc), folded_from=r.value))
        else:
            out.append(r)
    return out


def to_literal(v, type_name, loc):
    if type_name == "bool":
        return Literal("bool", bool(v), loc)
    if type_name == "int":
        return Literal("int", round(v), loc)
    return Literal("float", float(v), loc)


def dead_record_elimination(records):
    order = {r.path: {x.value for x in r.value.value} for r in records
             if r.op == "ATTR" and r.name == "xformOpOrder" and isinstance(r.value, Literal)}

    def is_dead(r):
        if r.op != "ATTR":
            return False
        if r.value is None:
            return True
        if r.name.startswith("xformOp:") and r.name not in order.get(r.path, set()):
            return True
        return isinstance(r.value, Literal) and FALLBACKS.get(r.name) == r.value.value

    kept = [r for r in records if not is_dead(r)]
    while True:                                   # 빈 over prim 제거 (반복)
        used = {r.path for r in kept if r.op == "ATTR"} | {r.path.rsplit("/", 1)[0] for r in kept}
        empty = {r.path for r in kept if r.op == "PRIM" and r.specifier == "over" and r.path not in used}
        if not empty:
            return kept
        kept = [r for r in kept if r.path not in empty]


def dump_ir(records):
    lines = []
    for r in records:
        if r.op == "PRIM":
            lines.append(f"PRIM  {r.path:<40} {r.specifier} {r.type_name or ''}".rstrip())
            continue
        line = f"ATTR  {r.path + '.' + r.name:<40} {r.type_name} {expr_to_str(r.value)}"
        if r.folded_from is not None:
            line = f"{line:<72} # folded: {expr_to_str(r.folded_from)}"
        lines.append(line)
    return "\n".join(lines)

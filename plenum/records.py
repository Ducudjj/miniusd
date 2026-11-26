"""7.5단계: 레코드 리스트로 평탄화 (Flatten to the record list)

합성·평가·검증이 끝난 stage를 '평평한 레코드 목록'으로 바꾼다.
4단계 IR과 모양은 비슷하지만 차이가 있다.

  4단계 IR       : 파일마다, 모든 opinion (서로 충돌하는 값 포함), 파일 안의 경로
  여기 레코드    : 장면 전체 하나, 속성마다 이긴 값 하나, 최종 stage 경로

    PRIM  /DC/Room1/A1                 def Xform
    ATTR  /DC/Room1/A1.totalU          int 42
    ATTR  /DC/Room1/A1.used            double sum(children.draw)   ← 최적화 전
    PRIM  /DC/Room1/A1/com5            def Xform
    ...

이 목록 위에서 최적화 패스(optimize.py)를 돌리고,
백엔드(backends/)가 목록을 읽어 .usda나 .obj를 만든다.
레코드는 깊이 우선 순서라서 백엔드는 앞에서부터 읽기만 하면 된다.
"""
from dataclasses import dataclass

from .ast_nodes import expr_to_str
from .compose import Stage


@dataclass
class FlatRecord:
    op: str                      # "PRIM" 또는 "ATTR"
    path: str                    # PRIM: prim 경로 / ATTR: 속성이 붙은 prim 경로
    specifier: str = None        # PRIM
    type_name: str = None        # PRIM: prim 타입 / ATTR: 값 타입
    name: str = None             # ATTR
    value: object = None         # ATTR: Expr (Literal 또는 Call)
    prop: object = None          # ATTR: 원본 Property (uniform, customData, rel 여부)
    source: object = None        # ATTR: 이긴 Opinion (출처 추적)


def flatten_stage(stage: Stage) -> list[FlatRecord]:
    out = []
    for prim in stage.walk():
        out.append(FlatRecord("PRIM", prim.path, prim.specifier, prim.type_name))
        for name, op in prim.resolved.items():
            out.append(FlatRecord("ATTR", prim.path, type_name=op.prop.type_name, name=name,
                                  value=op.value, prop=op.prop, source=op))
    return out


def dump_records(records) -> str:
    lines = []
    for r in records:
        if r.op == "PRIM":
            lines.append(f"PRIM  {r.path:<44} {r.specifier} {r.type_name or ''}")
        else:
            val = expr_to_str(r.value) if r.value is not None else "<none>"
            lines.append(f"ATTR  {r.path + '.' + r.name:<44} {r.type_name} {val}")
    return "\n".join(lines)

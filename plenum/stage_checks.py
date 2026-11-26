"""5.5단계: 합성된 stage에 대한 의미 검사

파일 하나만 봐서는 알 수 없고, 모든 레이어를 합친 뒤에야 판단할 수 있는 규칙.
예를 들어 rel 대상 prim은 다른 팀 파일에 정의되어 있을 수 있고,
Mesh의 points와 faceVertexIndices가 서로 다른 레이어에서 올 수도 있다.

  E206 rel 대상 경로가 합성된 stage에 존재하지 않음
  E207 xformOpOrder가 그 prim에 정의되지 않은 op 이름을 가리킴
  E208 Mesh: sum(faceVertexCounts) != len(faceVertexIndices)
  E209 Mesh: faceVertexIndices 값이 points 범위를 벗어남
"""
from .ast_nodes import Literal
from .compose import Stage
from .diagnostics import Diagnostics


def literal_value(op):
    """이긴 opinion이 리터럴이면 파이썬 값으로 (함수 호출이면 None)."""
    v = op.value if op else None
    if not isinstance(v, Literal):
        return None
    if v.kind in ("list", "tuple"):
        return [x.value for x in v.value]
    return v.value


def check_stage(stage: Stage, diags: Diagnostics):
    for prim in stage.walk():
        r = prim.resolved

        # E206: 관계 대상
        for name, op in r.items():
            if op.prop.is_rel and isinstance(op.value, Literal):
                targets = op.value.value if op.value.kind == "list" else [op.value]
                for t in targets:
                    if t.value not in stage.prims:
                        diags.error("E206", f"<{prim.path}>.{name} targets <{t.value}>, "
                                            f"which does not exist in the composed stage", t.loc)

        # E207: xformOpOrder
        order = literal_value(r.get("xformOpOrder"))
        if order:
            for op_name in order:
                if op_name not in r:
                    diags.error("E207", f"xformOpOrder on <{prim.path}> names '{op_name}', "
                                        f"which is not defined on that prim", r["xformOpOrder"].loc)

        # E208, E209: Mesh 위상(topology)
        if prim.type_name == "Mesh":
            counts = literal_value(r.get("faceVertexCounts"))
            idx = literal_value(r.get("faceVertexIndices"))
            pts = literal_value(r.get("points"))
            if counts is not None and idx is not None and sum(counts) != len(idx):
                diags.error("E208", f"Mesh <{prim.path}>: sum(faceVertexCounts) = {sum(counts)} but "
                                    f"len(faceVertexIndices) = {len(idx)}", r["faceVertexIndices"].loc)
            if idx is not None and pts is not None:
                bad = [i for i in idx if i < 0 or i >= len(pts)]
                if bad:
                    diags.error("E209", f"Mesh <{prim.path}>: faceVertexIndices {bad} out of range "
                                        f"(points has {len(pts)} entries, valid 0..{len(pts) - 1})",
                                r["faceVertexIndices"].loc)

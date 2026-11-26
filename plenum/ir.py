"""4단계: IR 생성

트리 모양의 AST를 '평평한 기록(record) 목록'으로 바꾼다. 기록 하나는
"이 파일이 이 경로에 대해 이런 말을 한다"는 opinion 하나다.

    PRIM  /DC/Room1/A1           def Xform            facility.usda:6
    REF   /DC/Room1/A1           @./classes/rack.usda@
    ATTR  /DC/Room1/A1/com5.slot int 1                ops.usda:9
    VSEL  /DC/Room1/A1/com5      spec = cpu
    VSET  /Server                spec: gpu            (gpu라는 variant가 존재함)
    ATTR  /Server.draw {spec=gpu}  double 1500        (gpu가 선택될 때만 유효)

경로는 아직 '파일 안의 경로'다. 이 기록들을 최종 장면(stage)의 어느 경로에
붙일지, 어느 opinion이 이길지는 다음 단계(composition)가 정한다.
기록 목록이 평평하기 때문에 composition은 "같은 경로·속성끼리 모아서
가장 강한 것 고르기"라는 단순한 작업이 된다.
"""
from dataclasses import dataclass, field

from .ast_nodes import Layer, PrimSpec, expr_to_str
from .diagnostics import Loc


@dataclass
class IRRecord:
    op: str          # PRIM, ATTR, REF, VSEL, VSET
    path: str        # 파일 안의 prim 경로
    loc: Loc
    data: dict = field(default_factory=dict)
    # 이 기록이 variant 본문 안에 있으면: ((소유 prim 경로, set, variant), ...)
    variant: tuple = ()


def lower(layer: Layer) -> list[IRRecord]:
    records: list[IRRecord] = []

    def prim(p: PrimSpec, parent: str, vctx: tuple):
        path = f"{parent}/{p.name}"
        records.append(IRRecord("PRIM", path, p.loc, {"specifier": p.specifier, "type": p.type_name}, vctx))
        for r in p.references:
            records.append(IRRecord("REF", path, r.loc, {"asset": r.asset, "target": r.prim_path}, vctx))
        for s, (v, loc) in p.variant_selections.items():
            records.append(IRRecord("VSEL", path, loc, {"set": s, "variant": v}, vctx))
        body(p, path, vctx)

    def body(node, path: str, vctx: tuple):
        for pr in node.properties:
            records.append(IRRecord("ATTR", path, pr.loc, {"prop": pr}, vctx))
        for c in node.children:
            prim(c, path, vctx)
        for vs in node.variant_sets:
            for v in vs.variants:
                records.append(IRRecord("VSET", path, v.loc, {"set": vs.name, "variant": v.name}, vctx))
                body(v, path, vctx + ((path, vs.name, v.name),))

    for p in layer.prims:
        prim(p, "", ())
    return records


def dump_ir(records: list[IRRecord]) -> str:
    lines = []
    for r in records:
        target = r.path
        if r.op == "ATTR":
            target += "." + r.data["prop"].name
        if r.variant:
            target += " " + "".join(f"{{{s}={v}}}" for _, s, v in r.variant)
        if r.op == "PRIM":
            detail = f"{r.data['specifier']} {r.data['type'] or ''}".strip()
        elif r.op == "ATTR":
            pr = r.data["prop"]
            val = expr_to_str(pr.value) if pr.value is not None else "<none>"
            unit = f" [{pr.custom_data['unit']}]" if "unit" in pr.custom_data else ""
            detail = f"{pr.type_name} {val}{unit}"
        elif r.op == "REF":
            detail = f"@{r.data['asset']}@" + (f"<{r.data['target']}>" if r.data["target"] else "")
        elif r.op == "VSEL":
            detail = f"{r.data['set']} = {r.data['variant']}"
        else:
            detail = f"{r.data['set']}: {r.data['variant']}"
        lines.append(f"{r.op:<5} {target:<40} {detail:<32} {r.loc}")
    return "\n".join(lines)

"""백엔드 1: .usda 텍스트

레코드는 깊이 우선 순서이므로, 경로의 깊이로 들여쓰기와 중괄호를 맞춘다.
references / variants / subLayers 같은 composition 정보는 레코드에 없으므로 출력에도 없다.
결과는 확장 문법(함수 호출)이 없는 순수 miniUSD다.
"""
from ..ast_nodes import Literal, format_literal


def emit_usda(records, root_file: str, default_prim: str | None = None) -> str:
    meta = []
    if default_prim:
        meta.append(f'    defaultPrim = "{default_prim}"')
    meta.append(f'    doc = "Flattened by Plenum from {root_file}"')
    out = ["#usda 1.0", "(", *meta, ")", ""]

    stack = []          # 열려 있는 prim 경로들
    first_in_block = [True]

    def close_until(path):
        while stack and not (path + "/").startswith(stack[-1] + "/"):
            stack.pop()
            out.append("    " * len(stack) + "}")
            first_in_block.pop()

    for r in records:
        if r.op == "PRIM":
            close_until(r.path.rsplit("/", 1)[0] or "")
            if not first_in_block[-1]:
                out.append("")
            first_in_block[-1] = False
            ind = "    " * len(stack)
            t = f"{r.type_name} " if r.type_name else ""
            name = r.path.rsplit("/", 1)[1]
            out.append(f'{ind}{r.specifier} {t}"{name}"')
            out.append(f"{ind}{{")
            stack.append(r.path)
            first_in_block.append(True)
        else:
            ind = "    " * len(stack)
            pr = r.prop
            if pr.is_rel:
                out.append(f"{ind}rel {r.name} = {format_literal(r.value)}")
            elif isinstance(r.value, Literal):
                meta = ""
                if pr.custom_data:
                    items = " ".join(f'string {k} = "{v}"' for k, v in pr.custom_data.items())
                    meta = f" (customData = {{{items}}})"
                q = ("custom " if pr.custom else "") + ("uniform " if pr.uniform else "")
                out.append(f"{ind}{q}{r.type_name} {r.name} = {format_literal(r.value)}{meta}")
            first_in_block[-1] = False
    close_until("")
    return "\n".join(out) + "\n"

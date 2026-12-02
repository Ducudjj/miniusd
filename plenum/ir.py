"""4단계: IR 출력 - annotated AST

이 컴파일러의 IR은 semantic.py가 정보를 채워 넣은 AST다. 파스 트리(--phase parse)와 비교하면:

  파스 트리                                   IR (annotated AST)
  ---------------------------------------    -----------------------------------------------------
  문법 규칙 모양 그대로 (prim, body, ...)       뜻 단위 노드 (Prim, Attr, Rel, Variant)
  이름은 그냥 글자: used                       이름이 선언과 연결됨: /Rack.used:double
  children.draw                               누구의 자식인지 정해짐: /Rack/*.draw
  sum(...)                                    결과 타입이 붙음: sum(...):double
  double powerLimit = 3000 (정수)             변환된 값: 3000.0 (int -> double)
  중첩된 위치만 있음                           모든 prim·속성에 전체 경로

예:
    Attr /Rack.headroom : double = remaining(/Rack.used:double, /Rack.powerLimit:double):double [W]
"""
from .ast_nodes import Layer, Literal, Member, Name, PrimSpec


def format_expr(e) -> str:
    if isinstance(e, Literal):
        return format_literal(e)
    if isinstance(e, Name):
        if e.decl is not None:
            return f"{e.decl.path}:{e.decl.type_name}"
        return f"{e.name}:external" if e.external else e.name
    if isinstance(e, Member):
        return f"{e.owner}/*.{e.attr}" if e.owner else f"{e.obj}.{e.attr}"
    args = ", ".join(format_expr(a) for a in e.args)
    return f"{e.func}({args}):{e.type}" if e.type else f"{e.func}({args})"


def format_literal(lit: Literal) -> str:
    k, v = lit.kind, lit.value
    if k == "string":
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if k == "bool":
        return "true" if v else "false"
    if k == "path":
        return f"<{v}>"
    if k == "list":
        return "[" + ", ".join(format_expr(x) for x in v) + "]"
    return repr(v)        # int, float (asset·dict 값은 의미 분석에서 이미 오류)


def dump_ir(layer: Layer) -> str:
    out = []

    def line(indent, text, loc=None):
        where = f"{loc.line}:{loc.col}" if loc else ""
        out.append(f"{where:<7} " + "  " * indent + text)

    def prim(p: PrimSpec, ind):
        line(ind, f"Prim {p.path} : {p.type_name or '-'} ({p.specifier})", p.loc)
        for r in p.references:
            line(ind + 1, f"ref @{r.asset}@" + (f"<{r.prim_path}>" if r.prim_path else ""), r.loc)
        for s, (v, loc) in p.variant_selections.items():
            line(ind + 1, f'select variant {s} = "{v}"', loc)
        body(p, ind + 1)

    def body(node, ind):
        for pr in node.properties:
            if pr.is_rel:
                target = format_expr(pr.value) if pr.value is not None else "(none)"
                line(ind, f"Rel {pr.path} -> {target}", pr.loc)
                continue
            text = f"Attr {pr.path} : {pr.type_name}"
            if pr.value is not None:
                text += f" = {format_expr(pr.value)}"
            if "unit" in pr.custom_data:
                text += f" [{pr.custom_data['unit']}]"
            if pr.cast:
                text += f" ({pr.cast})"
            if pr.custom:
                text += " custom"
            line(ind, text, pr.loc)
        for c in node.children:
            prim(c, ind)
        for vs in node.variant_sets:
            line(ind, f'VariantSet "{vs.name}"', vs.loc)
            for v in vs.variants:
                line(ind + 1, f'Variant "{v.name}"', v.loc)
                body(v, ind + 2)

    out.append(f"Layer {layer.file}")
    for asset, loc in layer.sublayers:
        line(1, f"subLayer @{asset}@", loc)
    if layer.default_prim:
        line(1, f'defaultPrim "{layer.default_prim}"')
    for p in layer.prims:
        prim(p, 1)
    return "\n".join(out)

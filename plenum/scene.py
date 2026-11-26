"""4단계: 장면 트리 만들기 (Scene)

AST를 '경로로 바로 찾을 수 있는' 장면 트리로 바꾼다.
이후 단계(평가, 검증, 출력)는 모두 이 트리를 본다.

    AST (파서 결과)                       장면 트리 (Stage)
    Prim "DC"                            prims["/DC"]              → StagePrim
      └─ Prim "Room1"           →        prims["/DC/Room1"]        → StagePrim
           └─ Attribute totalU           prims["/DC/Room1"].resolved["totalU"] → Opinion

AST와 다른 점:
  - 경로(문자열)로 아무 prim이나 바로 찾을 수 있다 (dict).
  - 속성마다 '값 + 어디서 왔는지(파일:줄)'를 함께 들고 다닌다. 오류 메시지가 원인 위치를 짚을 수 있는 이유.

이 버전은 파일 하나만 다루므로 합치기(composition)가 없다. 속성 값은 파일에 적힌 그대로다.
(여러 파일을 합치는 버전은 feature/composition 브랜치의 compose.py)
"""
from dataclasses import dataclass, field

from .ast_nodes import Layer, PrimSpec, expr_to_str
from .diagnostics import Loc


@dataclass
class Opinion:
    """속성 하나의 값과 출처."""
    value: object        # Expr (Literal 또는 Call)
    loc: Loc
    prop: object         # 원본 Property (타입, 단위, uniform 등)

    def source(self):
        return str(self.loc)


@dataclass
class StagePrim:
    path: str
    name: str
    specifier: str
    type_name: str | None
    children: list = field(default_factory=list)    # 자식 경로 (파일에 적힌 순서)
    resolved: dict = field(default_factory=dict)    # 속성 이름 -> Opinion


class Stage:
    def __init__(self, root_file, default_prim=None):
        self.root_file = root_file
        self.default_prim = default_prim
        self.prims: dict[str, StagePrim] = {}
        self.roots: list[str] = []

    def walk(self):
        """깊이 우선으로 모든 prim (출력 순서)."""
        def rec(path):
            yield self.prims[path]
            for c in self.prims[path].children:
                yield from rec(c)
        for r in self.roots:
            yield from rec(r)


def build_scene(layer: Layer, root_file: str) -> Stage:
    stage = Stage(root_file, layer.default_prim)

    def add(p: PrimSpec, parent: str):
        path = f"{parent}/{p.name}"
        if path in stage.prims:          # 이름 중복은 의미 분석(E104)에서 이미 보고됨: 첫 번째만 사용
            return
        prim = StagePrim(path, p.name, p.specifier, p.type_name)
        for pr in p.properties:
            prim.resolved.setdefault(pr.name, Opinion(pr.value, pr.loc, pr))
        stage.prims[path] = prim
        if parent:
            stage.prims[parent].children.append(path)
        else:
            stage.roots.append(path)
        for c in p.children:
            add(c, path)

    for p in layer.prims:
        add(p, "")
    return stage


def dump_scene(stage: Stage) -> str:
    lines = []
    for prim in stage.walk():
        depth = prim.path.count("/") - 1
        t = f" {prim.type_name}" if prim.type_name else ""
        lines.append(f"{'  ' * depth}{prim.path}  ({prim.specifier}{t})")
        for name, op in prim.resolved.items():
            val = expr_to_str(op.value) if op.value is not None else "<none>"
            lines.append(f"{'  ' * depth}    .{name} = {val}   [{op.source()}]")
    return "\n".join(lines)

"""AST(추상 구문 트리) 노드 정의.

AST는 '언어 구조' 기준으로 나뉜다. 파스 트리(parser.py의 Tree)와 달리 괄호·쉼표 같은 문법 기호가 없고,
메타데이터 `IDENT = 값`은 references / variants 같은 뜻 있는 칸으로 정리되어 있다.

    Layer           파일 하나 (subLayers, defaultPrim 포함)
    PrimSpec        def/over/class 블록 하나
    VariantSetSpec  variantSet "spec" = { "cpu" {...} "gpu" {...} }
    Property        attribute 또는 relationship 한 줄
    Expr            값: Literal / Name / Member / Call

'# semantic이 채움'이라고 적힌 칸은 parser가 비워 두고, 3단계(semantic.py)가 채운다.
그 칸까지 채워진 AST가 이 컴파일러의 IR(annotated AST)이다 (ir.py가 출력).
"""
from dataclasses import dataclass, field

from .diagnostics import Loc


# ---------- 값(식) ----------
@dataclass
class Literal:
    kind: str        # int, float, string, bool, list, path, asset, dict
    value: object
    loc: Loc


@dataclass
class Name:
    """같은 prim의 다른 속성 이름. 예: fits(used, powerLimit)의 used"""
    name: str
    loc: Loc
    decl: object = None      # semantic이 채움: 가리키는 속성의 Symbol (경로, 타입, 위치)
    external: bool = False   # semantic이 채움: 이 파일에 없고 다른 레이어에서 올 수 있음


@dataclass
class Member:
    """children.draw 형태. obj는 'children'만 허용한다."""
    obj: str
    attr: str
    loc: Loc
    owner: str = ""          # semantic이 채움: 자식들을 가진 prim의 경로 (/Rack → /Rack/*.draw)


@dataclass
class Call:
    """내장함수 호출. 예: sum(children.draw)"""
    func: str
    args: list
    loc: Loc
    type: str = ""           # semantic이 채움: 결과 타입 (double, int, bool)


# ---------- 구조 ----------
@dataclass
class Property:
    type_name: str           # "double", "int[]", "rel" ...
    name: str
    value: object | None     # Expr 또는 None (선언만 한 경우)
    loc: Loc
    custom_data: dict = field(default_factory=dict)   # {"unit": "W"}
    is_rel: bool = False
    custom: bool = False     # 'custom' 키워드: 스키마에 없는 사용자 정의 속성임을 표시
    path: str = ""           # semantic이 채움: /Rack.used, /Server{spec=gpu}.draw
    cast: str = ""           # semantic이 채움: 암시적 변환. 예: "int -> double"


@dataclass
class Reference:
    asset: str               # "./classes/rack.usda"
    prim_path: str | None    # "/Rack" 또는 None(=defaultPrim 사용)
    loc: Loc


@dataclass
class VariantSpec:
    name: str
    loc: Loc
    properties: list = field(default_factory=list)
    children: list = field(default_factory=list)
    variant_sets: list = field(default_factory=list)


@dataclass
class VariantSetSpec:
    name: str
    loc: Loc
    variants: list = field(default_factory=list)   # list[VariantSpec]


@dataclass
class PrimSpec:
    specifier: str           # "def" | "over" | "class"
    type_name: str | None    # "Rack" ... 또는 None (over)
    name: str
    loc: Loc
    references: list = field(default_factory=list)          # list[Reference]
    variant_selections: dict = field(default_factory=dict)  # set -> (variant, Loc)
    variant_set_names: list = field(default_factory=list)   # variantSets = [...]
    properties: list = field(default_factory=list)
    children: list = field(default_factory=list)
    variant_sets: list = field(default_factory=list)
    path: str = ""           # semantic이 채움: /DC/Room1/A1


@dataclass
class Layer:
    file: str
    sublayers: list = field(default_factory=list)    # list[(asset, Loc)]
    default_prim: str | None = None
    prims: list = field(default_factory=list)

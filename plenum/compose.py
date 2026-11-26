"""5단계: Composition

여러 파일의 IR 기록을 하나의 장면(stage)으로 합친다.

1) 레이어 스택 만들기: 루트 파일(LOCAL) + subLayers(SUBLAYER)를 재귀적으로 모음
2) 접붙이기(graft): 각 레이어의 기록을 stage 경로에 붙임
3) reference 펼치기: REF 기록을 만나면 그 파일을 읽어 대상 prim 아래 내용을
   현재 prim 아래로 접붙임 (분류: REFERENCE)
4) variant 적용: variant 본문 안의 기록은 '보류'해 두었다가, 그 variantSet의
   선택이 정해지면 선택된 variant의 기록만 적용 (분류: VARIANT)
5) 결정(resolve): 속성마다 opinion들 중 가장 강한 것을 고름

강도 순서 (과제 규칙):  LOCAL > VARIANT > REFERENCE > SUBLAYER
같은 분류 안에서는 먼저 붙은 것(seq가 작은 것)이 더 강하다.
예: subLayers = [a, b]면 a가 b보다 강함.

주의: 실제 OpenUSD에서는 subLayer가 루트와 같은 'L(local)'로 취급되어
reference보다 강하다. 과제 규칙은 subLayer를 가장 약하게 두므로,
reference가 subLayer 값을 가리는 경우 W201 경고로 알려준다.
"""
import os
from dataclasses import dataclass, field

from .ast_nodes import Literal, expr_to_str
from .diagnostics import Diagnostics, Loc
from .ir import IRRecord, lower
from .parser import parse
from .semantic import check as semantic_check

LOCAL, VARIANT, REFERENCE, SUBLAYER = "LOCAL", "VARIANT", "REFERENCE", "SUBLAYER"
RANK = {LOCAL: 4, VARIANT: 3, REFERENCE: 2, SUBLAYER: 1}


@dataclass
class Opinion:
    """stage 위의 opinion 하나: 값 + 어디서 왔는지."""
    value: object        # ATTR: Expr / PRIM: (specifier, type) / VSEL: variant 이름
    category: str
    seq: int
    loc: Loc
    via: str = ""        # 예: "variant spec=gpu selected at whatif.usda:8"
    prop: object = None  # ATTR일 때 원본 Property (타입, 단위 등)

    def key(self):
        return (RANK[self.category], -self.seq)

    def source(self):
        extra = f", {self.via}" if self.via else ""
        return f"{self.loc} [{self.category}{extra}]"


@dataclass
class StagePrim:
    path: str
    name: str
    children: list = field(default_factory=list)       # 자식 경로 (처음 등장한 순서)
    specs: list = field(default_factory=list)          # list[Opinion] value=(specifier, type)
    attrs: dict = field(default_factory=dict)          # 이름 -> list[Opinion]
    selections: dict = field(default_factory=dict)     # set -> list[Opinion]
    variant_defs: dict = field(default_factory=dict)   # set -> {variant: Loc}
    # resolve() 이후 채워짐
    specifier: str = "over"
    type_name: str | None = None
    resolved: dict = field(default_factory=dict)       # 속성 이름 -> 이긴 Opinion
    selected: dict = field(default_factory=dict)       # set -> variant 이름

    def strongest_selection(self, set_name):
        ops = self.selections.get(set_name)
        return max(ops, key=Opinion.key) if ops else None


class Stage:
    def __init__(self, root_file):
        self.root_file = root_file
        self.prims: dict[str, StagePrim] = {}
        self.roots: list[str] = []

    def ensure(self, path: str) -> StagePrim:
        if path in self.prims:
            return self.prims[path]
        parent, name = path.rsplit("/", 1)
        prim = StagePrim(path, name)
        self.prims[path] = prim
        if parent:
            p = self.ensure(parent)
            p.children.append(path)
        else:
            self.roots.append(path)
        return prim

    def walk(self):
        """깊이 우선으로 모든 prim (출력 순서)."""
        def rec(path):
            yield self.prims[path]
            for c in self.prims[path].children:
                yield from rec(c)
        for r in self.roots:
            yield from rec(r)


def remap(path: str, src: str, dst: str) -> str | None:
    """src 아래의 경로를 dst 아래로 옮긴다. src 밖이면 None."""
    if src == "/":
        return path if dst == "/" else dst + path
    if path == src:
        return dst
    if path.startswith(src + "/"):
        return (dst if dst != "/" else "") + path[len(src):]
    return None


class Composer:
    def __init__(self, root_path: str, diags: Diagnostics, sources: dict | None = None):
        self.root_abs = os.path.abspath(root_path)
        self.base_dir = os.path.dirname(self.root_abs)
        self.diags = diags
        self.sources = sources        # 테스트용: {절대경로: 텍스트}
        self.cache = {}               # 절대경로 -> (Layer, records)
        self.stage = Stage(self.display(self.root_abs))
        self.seq = 0
        self.ref_queue = []           # (dst_path, IRRecord, chain, 원본 파일)
        self.deferred = []            # 보류된 variant 기록들
        self.layer_stack = []         # [(display 이름, 분류)]

    # --- 파일 읽기 (1~4단계를 파일마다 한 번씩) ---
    def display(self, abs_path):
        return os.path.relpath(abs_path, self.base_dir)

    def exists(self, abs_path):
        return abs_path in self.sources if self.sources is not None else os.path.isfile(abs_path)

    def load(self, abs_path):
        if abs_path not in self.cache:
            if self.sources is not None:
                text = self.sources[abs_path]
            else:
                with open(abs_path, encoding="utf-8") as f:
                    text = f.read()
            layer = parse(text, self.display(abs_path), self.diags)
            semantic_check(layer, self.diags)
            self.cache[abs_path] = (layer, lower(layer))
        return self.cache[abs_path]

    def resolve_asset(self, from_abs, asset):
        return os.path.normpath(os.path.join(os.path.dirname(from_abs), asset))

    # --- 전체 흐름 ---
    def compose(self) -> Stage:
        stack = []
        self.collect_layer_stack(self.root_abs, LOCAL, [], stack)
        for abs_path, cat in stack:
            self.layer_stack.append((self.display(abs_path), cat))
            _, records = self.load(abs_path)
            via = "" if cat == LOCAL else f"subLayer {self.display(abs_path)}"
            self.graft(records, "/", "/", cat, via, [abs_path], abs_path)

        # reference와 variant는 서로를 새로 만들어낼 수 있으므로 더 이상 변화가 없을 때까지 반복
        while True:
            while self.ref_queue:
                self.expand_reference(*self.ref_queue.pop(0))
            if not self.apply_ready_variants():
                break
        self.resolve()
        return self.stage

    def collect_layer_stack(self, abs_path, cat, chain, out):
        if abs_path in chain:
            cycle = " → ".join(self.display(p) for p in chain + [abs_path])
            self.diags.error("E203", f"cyclic subLayer: {cycle}")
            return
        out.append((abs_path, cat))
        layer, _ = self.load(abs_path)
        for asset, loc in layer.sublayers:
            sub = self.resolve_asset(abs_path, asset)
            if not self.exists(sub):
                self.diags.error("E201", f"cannot resolve subLayer asset '{asset}'", loc)
                continue
            self.collect_layer_stack(sub, SUBLAYER, chain + [abs_path], out)

    # --- 접붙이기 ---
    def graft(self, records, src, dst, cat, via, chain, file_abs):
        for r in records:
            path = remap(r.path, src, dst)
            if path is None:
                continue
            self.seq += 1
            if r.variant:
                vctx = tuple((remap(o, src, dst), s, v) for o, s, v in r.variant)
                self.deferred.append((r, path, vctx, self.seq, chain, file_abs))
            else:
                self.apply(r, path, cat, self.seq, via, chain, file_abs)

    def apply(self, r: IRRecord, path, cat, seq, via, chain, file_abs):
        prim = self.stage.ensure(path)
        if r.op == "PRIM":
            prim.specs.append(Opinion((r.data["specifier"], r.data["type"]), cat, seq, r.loc, via))
        elif r.op == "ATTR":
            pr = r.data["prop"]
            prim.attrs.setdefault(pr.name, []).append(Opinion(pr.value, cat, seq, r.loc, via, pr))
        elif r.op == "REF":
            self.ref_queue.append((path, r, chain, file_abs))
        elif r.op == "VSEL":
            prim.selections.setdefault(r.data["set"], []).append(
                Opinion(r.data["variant"], cat, seq, r.loc, via))
        elif r.op == "VSET":
            prim.variant_defs.setdefault(r.data["set"], {})[r.data["variant"]] = r.loc

    # --- reference ---
    def expand_reference(self, dst, r: IRRecord, chain, from_abs):
        asset, target = r.data["asset"], r.data["target"]
        abs_path = self.resolve_asset(from_abs, asset)
        if not self.exists(abs_path):
            self.diags.error("E201", f"cannot resolve asset '{asset}'", r.loc)
            return
        if abs_path in chain:
            cycle = " → ".join(self.display(p) for p in chain + [abs_path])
            self.diags.error("E203", f"cyclic reference: {cycle}", r.loc)
            return
        layer, records = self.load(abs_path)
        if target is None:
            if not layer.default_prim:
                self.diags.error("E204", f"'{asset}' has no defaultPrim; write the target like "
                                         f"@{asset}@</PrimName>", r.loc)
                return
            target = "/" + layer.default_prim
        if not any(x.op == "PRIM" and x.path == target and not x.variant for x in records):
            self.diags.error("E204", f"reference target <{target}> not found in '{asset}'", r.loc)
            return
        self.graft(records, target, dst, REFERENCE, f"reference {asset}", chain + [abs_path], abs_path)

    # --- variant ---
    def apply_ready_variants(self) -> bool:
        """선택이 정해진 variant의 보류 기록을 적용. 하나라도 적용하면 True."""
        progress = False
        remaining = []
        for item in self.deferred:
            r, path, vctx, seq, chain, file_abs = item
            ok, via = True, []
            for owner, set_name, variant in vctx:
                prim = self.stage.prims.get(owner)
                sel = prim.strongest_selection(set_name) if prim else None
                if sel is None or sel.value != variant:
                    ok = False
                    break
                via.append(f"variant {set_name}={variant} selected at {sel.loc}")
            if ok:
                self.apply(r, path, VARIANT, seq, "; ".join(via), chain, file_abs)
                progress = True
            else:
                remaining.append(item)
        self.deferred = remaining
        return progress

    # --- 결정 ---
    def resolve(self):
        # 출력 순서: prim이 처음 'def'된 순서 (over만 먼저 나온 스냅샷 때문에 순서가 뒤섞이지 않게)
        def first_def(path):
            seqs = [o.seq for o in self.stage.prims[path].specs if o.value[0] == "def"]
            return min(seqs) if seqs else float("inf")
        self.stage.roots.sort(key=first_def)
        for prim in self.stage.prims.values():
            prim.children.sort(key=first_def)

        for prim in self.stage.prims.values():
            # prim 종류와 타입
            defs = [o for o in prim.specs if o.value[0] == "def"]
            if defs:
                prim.specifier = "def"
            elif any(o.value[0] == "class" for o in prim.specs):
                prim.specifier = "class"
            else:
                prim.specifier = "over"
                loc = prim.specs[0].loc if prim.specs else None
                self.diags.warning("W202", f"prim <{prim.path}> is only 'over'ed and never defined "
                                           f"(typo in the name?)", loc)
            typed = [o for o in prim.specs if o.value[1]]
            if typed:
                prim.type_name = max(typed, key=Opinion.key).value[1]

            # variant 선택 확인
            for set_name, ops in prim.selections.items():
                win = max(ops, key=Opinion.key)
                defs_ = prim.variant_defs.get(set_name)
                if defs_ is None:
                    self.diags.error("E202", f"variantSet '{set_name}' is not defined on <{prim.path}>", win.loc)
                elif win.value not in defs_:
                    self.diags.error("E202", f"variant '{win.value}' not found in variantSet '{set_name}' "
                                             f"(available: {', '.join(defs_)})", win.loc)
                else:
                    prim.selected[set_name] = win.value
            for set_name in prim.variant_defs:
                if set_name not in prim.selections:
                    self.diags.warning("W203", f"no selection for variantSet '{set_name}' on <{prim.path}>",
                                       next(iter(prim.variant_defs[set_name].values())))

            # 속성마다 가장 강한 opinion
            for name, ops in prim.attrs.items():
                win = max(ops, key=Opinion.key)
                prim.resolved[name] = win
                types = {o.prop.type_name for o in ops}
                if len(types) > 1:
                    self.diags.error("E205", f"<{prim.path}>.{name} is declared with different types "
                                             f"across layers: {', '.join(sorted(types))}", win.loc,
                                     [f"{o.prop.type_name} at {o.source()}" for o in ops])
                if win.category == REFERENCE:
                    for o in ops:
                        if o.category == SUBLAYER and value_text(o) != value_text(win):
                            self.diags.warning(
                                "W201", f"subLayer opinion {name} = {value_text(o)} is shadowed by "
                                        f"reference opinion {value_text(win)} ({win.loc}); "
                                        f"in this course's strength order, reference beats subLayer", o.loc)


def value_text(o: Opinion) -> str:
    return expr_to_str(o.value) if o.value is not None else "<none>"


def compose(root_path, diags, sources=None) -> tuple[Stage, Composer]:
    c = Composer(root_path, diags, sources)
    return c.compose(), c


def dump_stage(stage: Stage) -> str:
    """모든 opinion을 강한 순서로, 이긴 것에 '*' 표시 (--emit stage)."""
    lines = []
    for prim in stage.walk():
        t = f" {prim.type_name}" if prim.type_name else ""
        sel = "".join(f" {{{s}={v}}}" for s, v in prim.selected.items())
        lines.append(f"{prim.path}  ({prim.specifier}{t}){sel}")
        for set_name, ops in prim.selections.items():
            lines.append(f"    {{{set_name}}}  (variant selection)")
            win = prim.strongest_selection(set_name)
            for o in sorted(ops, key=Opinion.key, reverse=True):
                mark = "*" if o is win else " "
                lines.append(f"      {mark} {o.value:<34} {o.source()}")
        for name, ops in prim.attrs.items():
            lines.append(f"    .{name}")
            for o in sorted(ops, key=Opinion.key, reverse=True):
                mark = "*" if o is prim.resolved.get(name) else " "
                val = f"{o.prop.type_name} {value_text(o)}"
                lines.append(f"      {mark} {val:<34} {o.source()}")
    return "\n".join(lines)

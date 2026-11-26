"""단계별 입력 테스트와 예상 출력 (제안서 3번 항목과 같은 구성).

실행: python -m pytest -q
"""
import os
import textwrap

import pytest

from plenum.ast_nodes import dump_ast
from plenum.compiler import build, plan
from plenum.diagnostics import Diagnostics
from plenum.lexer import tokenize
from plenum.parser import parse
from plenum.semantic import check

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples", "datacenter")


def toks(src):
    d = Diagnostics()
    return [repr(t) for t in tokenize(src, "t.usda", d)][:-1], d


def sem(src):
    d = Diagnostics()
    check(parse(textwrap.dedent(src), "t.usda", d), d)
    return d


def write(tmp_path, files: dict):
    for name, text in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text))
    return str(tmp_path / "root.usda")


# ---------------- 1. Lexer ----------------
def test_lexer_attribute():
    t, d = toks("int cpuCores = 32")
    assert t == ["IDENT(int)", "IDENT(cpuCores)", "'='", "INT(32)"]
    assert not d.items


def test_lexer_asset_path_and_call():
    assert toks("references = @./classes/server.usda@")[0] == \
        ["IDENT(references)", "'='", "ASSET(./classes/server.usda)"]
    assert toks('usage(</DC/Room1/A1/com6>, "cpuUsage")')[0] == \
        ["IDENT(usage)", "'('", "PATH(/DC/Room1/A1/com6)", "','", "STRING(cpuUsage)", "')'"]


def test_lexer_namespaced_identifier():
    assert toks("bool check:power = 1")[0][1] == "IDENT(check:power)"


def test_lexer_errors():
    _, d = toks('string status = "up')
    assert d.codes() == ["L001"] and d.items[0].loc.col == 17
    _, d = toks("int slot = 3$")
    assert d.codes() == ["L002"]


# ---------------- 2. Parser ----------------
def test_parser_builds_ast():
    d = Diagnostics()
    layer = parse(textwrap.dedent('''
        def Xform "com5" (
            references = @./classes/server.usda@
            variants = { string spec = "cpu" }
        )
        {
            int slot = 1
            double used = sum(children.draw)
        }
    '''), "t.usda", d)
    assert not d.items
    text = dump_ast(layer)
    assert 'Prim(def, Xform, "com5")' in text
    assert "references = ./classes/server.usda" in text
    assert 'variant spec = "cpu"' in text
    assert "Attribute(int, slot, 1)" in text
    assert "Attribute(double, used, sum(children.draw))" in text


def test_parser_slide_style_variant_selection():
    d = Diagnostics()
    layer = parse('def Cube "Crate" ( variants = {size="large"} ) { }', "t.usda", d)
    assert layer.prims[0].variant_selections["size"][0] == "large"


def test_parser_missing_value():
    d = Diagnostics()
    parse('def Xform "com5" { int slot = }', "t.usda", d)
    assert d.codes() == ["P001"] and "expected value" in d.items[0].message


def test_parser_recovers_and_keeps_going():
    d = Diagnostics()
    layer = parse(textwrap.dedent('''
        def Xform "com5" {
            int slot = = 1
            int heightU = 1
        }
        def Xform "com6" { int slot = 2 }
    '''), "t.usda", d)
    assert d.codes() == ["P001"]
    assert [p.name for p in layer.prims] == ["com5", "com6"]
    assert [p.name for p in layer.prims[0].properties] == ["heightU"]


def test_parser_missing_brace_at_eof():
    d = Diagnostics()
    layer = parse('def Xform "com5" { int slot = 1', "t.usda", d)
    assert d.codes() == ["P002"]
    assert layer.prims[0].properties[0].name == "slot"


# ---------------- 3. Semantic analysis ----------------
@pytest.mark.parametrize("src,code", [
    ('def Server "com5" {}', "E101"),
    ('def Xform "a" { int cpuCores = "many" }', "E102"),
    ('def Xform "a" { float3 c = (1, 0) }', "E102"),
    ('def Xform "r" { def Xform "com5" {} def Xform "com5" {} }', "E104"),
    ('def Xform "a" { int slot = -1 }', "E105"),
    ('def Xform "a" { double x = avg(children.draw) }', "E106"),
    ('def "a" {}', "E107"),
    ('def Xform "a" { int x = 1  int x = 2 }', "E109"),
    ('def Xform "a" { double x = fits(a, b) }', "E102"),
    ('def Cube "c" { int size = 1 }', "E102"),
])
def test_semantic_errors(src, code):
    assert code in sem(src).codes()


def test_semantic_ok():
    assert not sem('''
        def Xform "Rack" {
            int totalU = 42
            double used = sum(children.draw) (customData = {string unit = "W"})
            bool check:power = fits(used, totalU)
        }''').items


# ---------------- 5. Composition ----------------
STRENGTH_FILES = {
    "rack.usda": '''
        #usda 1.0
        ( defaultPrim = "Rack" )
        def Xform "Rack" { double powerLimit = 3000 }
    ''',
    "facility.usda": '''
        over "DC" { over "A1" { double powerLimit = 2500 } }
    ''',
}


def strength_root(local=True, variant=True, reference=True):
    sel = 'variants = { string feed = "dual" }' if variant else ""
    ref = "references = @./rack.usda@" if reference else ""
    loc = "double powerLimit = 5000" if local else ""
    return f'''
        #usda 1.0
        ( subLayers = [@./facility.usda@] )
        def Xform "DC" {{
            def Xform "A1" ( {ref} variantSets = "feed" {sel} ) {{
                {loc}
                variantSet "feed" = {{
                    "single" {{ }}
                    "dual" {{ double powerLimit = 6000 }}
                }}
            }}
        }}
    '''


@pytest.mark.parametrize("kwargs,expected", [
    (dict(), 5000),                                              # LOCAL
    (dict(local=False), 6000),                                   # VARIANT
    (dict(local=False, variant=False), 3000),                    # REFERENCE
    (dict(local=False, variant=False, reference=False), 2500),   # SUBLAYER
])
def test_strength_order(tmp_path, kwargs, expected):
    root = write(tmp_path, {**STRENGTH_FILES, "root.usda": strength_root(**kwargs)})
    r = build(root)
    assert r.evaluator.get("/DC/A1", "powerLimit").v == expected


def test_shadowed_sublayer_warning(tmp_path):
    root = write(tmp_path, {**STRENGTH_FILES, "root.usda": strength_root(local=False, variant=False)})
    assert "W201" in build(root).diags.codes()


def test_unknown_variant(tmp_path):
    root = write(tmp_path, {**STRENGTH_FILES, "root.usda":
                            strength_root().replace('"dual" }', '"arm" }').replace('feed = "dual"', 'feed = "arm"')})
    assert "E202" in build(root).diags.codes()


def test_cyclic_reference(tmp_path):
    root = write(tmp_path, {
        "root.usda": 'def Xform "A" ( references = @./a.usda@ ) {}',
        "a.usda": '( defaultPrim = "X" )\ndef Xform "X" { def Xform "Y" ( references = @./b.usda@ ) {} }',
        "b.usda": '( defaultPrim = "Z" )\ndef Xform "Z" { def Xform "W" ( references = @./a.usda@ ) {} }',
    })
    d = build(root).diags
    assert "E203" in d.codes()
    assert "a.usda → b.usda → a.usda" in d.format()


def test_missing_asset(tmp_path):
    root = write(tmp_path, {"root.usda": 'def Xform "A" ( references = @./switch.usda@ ) {}'})
    assert "E201" in build(root).diags.codes()


def test_over_only_typo(tmp_path):
    root = write(tmp_path, {"root.usda": 'def Xform "DC" {}\nover "DCC" { int x = 1 }'})
    assert "W202" in build(root).diags.codes()


# ---------------- 6. Evaluation ----------------
def test_evaluation_values():
    r = build(os.path.join(EXAMPLES, "dc.usda"))
    g = r.evaluator.get
    assert g("/DC/Room1/A1", "used").v == 2300
    assert g("/DC/Room1/A1", "machines").v == 3
    assert g("/DC/Room1/A1", "headroom").v == 700
    assert g("/Monitors", "com6Load").v == 87.5


@pytest.mark.parametrize("body,code", [
    ("double a = sum(b)\n double b = sum(a)", "E401"),
    ('double x = usage(</DC/com9>, "cpuUsage")', "E402"),
    ("double x = remaining(nothing, 1)", "E403"),
    ('double w = 400 (customData = {string unit = "W"})\n'
     ' double g = 128 (customData = {string unit = "GB"})\n bool ok = fits(w, g)', "E404"),
])
def test_evaluation_errors(tmp_path, body, code):
    root = write(tmp_path, {"root.usda": f'def Xform "DC" {{\n {body}\n}}'})
    assert code in build(root).diags.codes()


# ---------------- 7. Validation ----------------
def test_baseline_passes():
    r = build(os.path.join(EXAMPLES, "dc.usda"))
    assert not r.diags.items, r.diags.format()


def test_whatif_overlap_and_power():
    r = build(os.path.join(EXAMPLES, "whatif.usda"))
    assert sorted(r.diags.codes()) == ["E301", "E302"]
    msg = r.diags.format()
    assert "com5 (U1-2) and com6 (U2-3)" in msg
    assert "3400 W" in msg and "spec=gpu selected at whatif.usda" in msg


DC_SMALL = {
    "server.usda": '''
        ( defaultPrim = "S" )
        def Xform "S" {
            int cores = 64
            int memoryGB = 512
            string status = "up"
        }
    ''',
}


def dc_root(slot=1, height=1, job_cores=8, status=None, target="/DC/R/s1", load=None):
    st = f'string status = "{status}"' if status else ""
    return f'''
        def Xform "DC" {{
            def Xform "R" {{
                int totalU = 42
                def Xform "s1" ( references = @./server.usda@ ) {{
                    int slot = {slot}
                    int heightU = {height}
                    {st}
                }}
            }}
        }}
        def Scope "Jobs" {{
            def Scope "J" {{ int reqCores = {job_cores}  int reqMemoryGB = 1  rel target = <{target}> }}
        }}
    '''


@pytest.mark.parametrize("kwargs,code", [
    (dict(slot=42, height=2), "E303"),
    (dict(job_cores=80), "E305"),
    (dict(target="/DC/R/s9"), "E306"),
    (dict(status="down"), "E307"),
])
def test_validation_errors(tmp_path, kwargs, code):
    root = write(tmp_path, {**DC_SMALL, "root.usda": dc_root(**kwargs)})
    assert code in build(root).diags.codes()


# ---------------- 8. Code generation ----------------
def test_flatten_output():
    r = build(os.path.join(EXAMPLES, "dc.usda"))
    flat = r.flat
    assert "references" not in flat and "variants" not in flat and "subLayers" not in flat
    assert "sum(" not in flat and "fits(" not in flat
    assert "double used = 2300" in flat
    assert "bool check:power = 1" in flat
    assert "Result: PASS (0 errors, 0 warnings)" in r.report


def test_flatten_output_reparses_cleanly():
    """출력 파일은 확장 문법이 없는 순수 miniUSD이므로 다시 컴파일해도 오류가 없어야 한다."""
    r = build(os.path.join(EXAMPLES, "dc.usda"))
    d = Diagnostics()
    check(parse(r.flat, "flat.usda", d), d)
    assert not d.items


def test_plan():
    out = plan(os.path.join(EXAMPLES, "dc.usda"), os.path.join(EXAMPLES, "whatif.usda"))
    assert "variant spec: cpu → gpu" in out
    assert "used: 2300 → 3400" in out
    assert "2 new error(s)" in out


# ================= 수업 자료 요구사항 (01_Introduction 슬라이드 9 노트) =================
SLIDES = os.path.join(os.path.dirname(__file__), "..", "examples", "slides")


def test_professor_sample_answers():
    """슬라이드 예제 Q1~Q3의 정답."""
    r = build(os.path.join(SLIDES, "scene.usda"), opt=0)
    assert not r.diags.errors, r.diags.format()
    g = r.evaluator.get
    assert g("/World/Crate", "size").v == 3.0                       # Q1: variant large
    assert g("/World/Line1/Slot_B", "visibility").v == "invisible"  # Q2: subLayer override
    assert r.stage.prims["/World/Line1/Slot_B/Body"].type_name == "Mesh"   # Q3: reference grafted
    assert g("/World/Line1/Slot_A", "xformOp:translate").v == [2, 0, 0]   # local beats reference


@pytest.mark.parametrize("src,code,text", [
    ('def Xform "a" { int slott = 1 }', "E112", "did you mean 'slot'"),
    ('def Cube "c" { double radius = 1 }', "E112", "unknown attribute name 'radius'"),
    ('def Scope "s" { float3 xformOp:translate = (0, 0, 0) }', "E112", "Scope has no transform"),
    ('def Xform "a" { float3 x = 5 }', "E112", ""),
    ('def Xform "a" { custom float3 x = 5 }', "E102", "expects float3"),
    ('def Xform "a" { token visibility = "hidden" }', "E113", "allowed"),
    ('def Xform "a" { int draw = 400 }', "E102", "must be double"),
])
def test_semantic_schema(src, code, text):
    d = sem(src)
    assert code in d.codes(), d.format()
    assert text in d.format()


def test_custom_attribute_is_allowed():
    assert not sem('def Xform "a" { custom double myValue = 1 }').items


def test_symbol_table_over_paths():
    d = Diagnostics()
    syms = check(parse('def Xform "R" { int totalU = 42  def Xform "s" { int slot = 1 } }', "t.usda", d), d)
    assert set(syms.table) == {"/R", "/R.totalU", "/R/s", "/R/s.slot"}


@pytest.mark.parametrize("body,code", [
    ('def Xform "a" { custom rel link = </nowhere> }', "E206"),
    ('def Xform "a" { uniform token[] xformOpOrder = ["xformOp:translate"] }', "E207"),
    ('def Mesh "m" { point3f[] points = [(0,0,0), (1,0,0), (1,1,0)]\n'
     ' int[] faceVertexCounts = [4]\n int[] faceVertexIndices = [0, 1, 2] }', "E208"),
    ('def Mesh "m" { point3f[] points = [(0,0,0), (1,0,0), (1,1,0)]\n'
     ' int[] faceVertexCounts = [3]\n int[] faceVertexIndices = [0, 1, 7] }', "E209"),
])
def test_stage_checks(tmp_path, body, code):
    root = write(tmp_path, {"root.usda": body})
    assert code in build(root).diags.codes()


def test_xformop_order_from_another_layer_is_ok(tmp_path):
    """op가 다른 레이어에 정의되어 있으면 합성 후에는 문제 없음 (그래서 stage 단계에서 검사)."""
    root = write(tmp_path, {
        "root.usda": '( subLayers = [@./b.usda@] )\n'
                     'def Xform "a" { uniform token[] xformOpOrder = ["xformOp:translate"] }',
        "b.usda": 'over "a" { float3 xformOp:translate = (1, 2, 3) }',
    })
    assert "E207" not in build(root).diags.codes()


# ---------------- 레코드 리스트 + 최적화 패스 ----------------
def test_constant_folding_pass():
    r = build(os.path.join(EXAMPLES, "dc.usda"))
    assert "fold  /DC/Room1/A1.used: sum(...) → 2300" in r.pass_report
    assert all(not (rec.op == "ATTR" and type(rec.value).__name__ == "Call") for rec in r.records)


def test_dead_record_elimination(tmp_path):
    root = write(tmp_path, {"root.usda": '''
        def Xform "a" {
            float3 xformOp:translate = (1, 0, 0)
            float3 xformOp:scale = (2, 2, 2)
            uniform token[] xformOpOrder = ["xformOp:translate"]
            token visibility = "inherited"
        }
        over "a" { over "empty" { } }
    '''})
    r1, r0 = build(root, opt=1), build(root, opt=0)
    assert "xformOp:scale: not listed in xformOpOrder" in r1.pass_report
    assert 'visibility = "inherited": same as the fallback' in r1.pass_report
    assert "/a/empty: empty 'over'" in r1.pass_report
    assert "xformOp:scale" not in r1.flat and "xformOp:scale" in r0.flat
    assert len(r1.records) < len(r0.records)


# ---------------- 백엔드 2개 ----------------
def test_obj_backend():
    r = build(os.path.join(SLIDES, "scene.usda"))
    obj = r.obj
    assert "o World/Line1/Slot_A/Body" in obj
    assert "o World/Line1/Slot_B/Body" not in obj        # invisible은 자식까지 숨김
    assert "o World/Crate" in obj
    # Slot_A의 Body는 (2, 0, 0)만큼 이동: 첫 정점 (-1,0,-1) → (1,0,-1)
    body = obj.split("o World/Line1/Slot_A/Body")[1].splitlines()
    assert body[1] == "v 1.0000 0.0000 -1.0000"


def test_obj_slot_placement():
    r = build(os.path.join(EXAMPLES, "dc.usda"))
    assert "o DC/Room1/A1/com7/Chassis" in r.obj      # slot 4 → 0.3만큼 위


# ---------------- usdcat 비교 도구 ----------------
def test_diff_identical_and_different(tmp_path):
    from plenum.diff import diff_files
    r = build(os.path.join(SLIDES, "scene.usda"), opt=0)
    ours = tmp_path / "ours.usda"
    ours.write_text(r.flat)
    # usdcat 스타일: 3.0 표기, 삼중따옴표 doc
    theirs = tmp_path / "theirs.usda"
    theirs.write_text(r.flat.replace("double size = 3", "double size = 3.0")
                      .replace('doc = "Flattened by Plenum from scene.usda"', 'doc = """Generated by usdcat\n"""'))
    text, n = diff_files(str(ours), str(theirs))
    assert n == 0, text
    theirs.write_text(r.flat.replace('"invisible"', '"inherited"'))
    text, n = diff_files(str(ours), str(theirs))
    assert n == 1 and "Slot_B.visibility" in text

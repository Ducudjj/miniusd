"""단계별 입력 테스트와 예상 출력.

실행: python -m pytest -q
"""
import os
import textwrap

import pytest

from plenum.ast_nodes import dump_ast
from plenum.compiler import compile_file, plan
from plenum.diagnostics import Diagnostics
from plenum.lexer import tokenize
from plenum.optimize import format_pass_log
from plenum.parser import parse
from plenum.semantic import check

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples", "datacenter")
DC = os.path.join(EXAMPLES, "dc.usda")
WHATIF = os.path.join(EXAMPLES, "whatif.usda")


def codes(diags):
    return [d.code for d in diags.items]


def toks(src):
    d = Diagnostics()
    return [repr(t) for t in tokenize(src, "t.usda", d)][:-1], d


def sem(src):
    d = Diagnostics()
    check(parse(textwrap.dedent(src), "t.usda", d), d)
    return d


def run(tmp_path, text, files=None, opt=1):
    """임시 폴더에 파일을 만들고 컴파일."""
    for name, body in (files or {}).items():
        (tmp_path / name).write_text(textwrap.dedent(body))
    root = tmp_path / "root.usda"
    root.write_text(textwrap.dedent(text))
    return compile_file(str(root), opt=opt)


# ---------------- 1. Lexer ----------------
def test_lexer_attribute():
    t, d = toks("int cpuCores = 32")
    assert t == ["IDENT(int)", "IDENT(cpuCores)", "'='", "INT(32)"]
    assert not d.items


def test_lexer_asset_path_and_call():
    assert toks('usage(@./snapshot.usda@, </Metrics/com6>, "cpuUsage")')[0] == \
        ["IDENT(usage)", "'('", "ASSET(./snapshot.usda)", "','", "PATH(/Metrics/com6)", "','",
         "STRING(cpuUsage)", "')'"]


def test_lexer_namespaced_identifier():
    assert toks("bool check:power = 1")[0][1] == "IDENT(check:power)"


def test_lexer_errors():
    _, d = toks('string status = "up')
    assert codes(d) == ["L001"] and d.items[0].loc.col == 17
    _, d = toks("int slot = 3$")
    assert codes(d) == ["L002"]


# ---------------- 2. Parser ----------------
def test_parser_builds_ast():
    d = Diagnostics()
    layer = parse(textwrap.dedent('''
        def Xform "A1"
        {
            int totalU = 42
            double used = sum(children.draw)
            def Xform "com5" { int slot = 1 }
        }
    '''), "t.usda", d)
    assert not d.items
    text = dump_ast(layer)
    assert 'Prim(def, Xform, "A1")' in text
    assert "Attribute(int, totalU, 42)" in text
    assert "Attribute(double, used, sum(children.draw))" in text
    assert 'Prim(def, Xform, "com5")' in text


def test_parser_missing_value():
    d = Diagnostics()
    parse('def Xform "com5" { int slot = }', "t.usda", d)
    assert codes(d) == ["P001"] and "expected value" in d.items[0].message


def test_parser_recovers_and_keeps_going():
    d = Diagnostics()
    layer = parse(textwrap.dedent('''
        def Xform "com5" {
            int slot = = 1
            int heightU = 1
        }
        def Xform "com6" { int slot = 2 }
    '''), "t.usda", d)
    assert codes(d) == ["P001"]
    assert [p.name for p in layer.prims] == ["com5", "com6"]
    assert [p.name for p in layer.prims[0].properties] == ["heightU"]


def test_parser_missing_brace_at_eof():
    d = Diagnostics()
    layer = parse('def Xform "com5" { int slot = 1', "t.usda", d)
    assert codes(d) == ["P002"]
    assert layer.prims[0].properties[0].name == "slot"


@pytest.mark.parametrize("src", [
    '( subLayers = [@./a.usda@] )\ndef Xform "a" {}',
    'def Xform "a" ( references = @./b.usda@ ) {}',
    'def Xform "a" ( variants = { string spec = "cpu" } ) {}',
    'def Xform "a" { variantSet "spec" = { "cpu" { int cores = 1 } } int slot = 1 }',
])
def test_composition_is_rejected_clearly(src):
    """composition 문법은 무시하지 않고 P005로 알려준 뒤 나머지는 계속 읽는다."""
    d = Diagnostics()
    layer = parse(src, "t.usda", d)
    assert "P005" in codes(d)
    assert "P001" not in codes(d)
    assert layer.prims[0].name == "a"


# ---------------- 3. Semantic analysis (슬라이드 9 노트의 채점 항목) ----------------
@pytest.mark.parametrize("src,code", [
    ('def Server "com5" {}', "E101"),                                         # 모르는 prim 타입
    ('def Xform "a" { int cpuCores = "many" }', "E102"),
    ('def Xform "a" { custom float3 x = 5 }', "E102"),                        # float3 x = 5
    ('def Xform "r" { def Xform "com5" {} def Xform "com5" {} }', "E104"),    # 형제 이름 중복
    ('def Xform "a" { int slot = -1 }', "E105"),
    ('def Xform "a" { double used = avg(children.draw) }', "E106"),
    ('def "a" {}', "E107"),
    ('def Xform "a" { int slot = 1  int slot = 2 }', "E109"),
    ('def Xform "a" { bool check:x = sum(children.draw) }', "E102"),
    ('def Cube "c" { int size = 1 }', "E102"),
    ('def Xform "a" { custom rel link = </nowhere> }', "E206"),               # rel 대상 없음
    ('def Xform "a" { uniform token[] xformOpOrder = ["xformOp:translate"] }', "E207"),
    (('def Mesh "m" { point3f[] points = [(0,0,0), (1,0,0), (1,1,0)]\n'
      ' int[] faceVertexCounts = [4]\n int[] faceVertexIndices = [0, 1, 2] }'), "E208"),
    (('def Mesh "m" { point3f[] points = [(0,0,0), (1,0,0), (1,1,0)]\n'
      ' int[] faceVertexCounts = [3]\n int[] faceVertexIndices = [0, 1, 7] }'), "E209"),
    ('over "nowhere" { int slot = 1 }', "W202"),                              # 없는 경로에 over (경고)
])
def test_semantic_errors(src, code):
    assert code in codes(sem(src))


def test_over_is_only_a_warning():
    d = sem('over "nowhere" { int slot = 1 }')
    assert codes(d) == ["W202"] and not d.errors


def test_rel_can_point_forward():
    """rel이 파일 뒤쪽에 정의된 prim을 가리켜도 된다 (심볼 테이블을 다 만든 뒤 확인하므로)."""
    assert not sem('def Scope "J" { rel target = </S> }\ndef Xform "S" { int cores = 4 }').items


@pytest.mark.parametrize("src,code,text", [
    ('def Xform "a" { int slott = 1 }', "E112", "did you mean 'slot'"),
    ('def Cube "c" { double radius = 1 }', "E112", "unknown attribute name 'radius'"),
    ('def Scope "s" { float3 xformOp:translate = (0, 0, 0) }', "E112", "Scope has no transform"),
    ('def Xform "a" { token visibility = "hidden" }', "E113", "allowed"),
    ('def Xform "a" { int draw = 400 }', "E102", "must be double"),
    ('def Xform "a" { double x = usage(</a>) }', "E110", "2 or 3"),
])
def test_semantic_schema(src, code, text):
    d = sem(src)
    assert code in codes(d), d.format()
    assert text in d.format()


def test_custom_attribute_is_allowed():
    assert not sem('def Xform "a" { custom double myValue = 1 }').items


def test_symbol_table_over_paths():
    d = Diagnostics()
    syms = check(parse('def Xform "R" { int totalU = 42  def Xform "s" { int slot = 1 } }', "t.usda", d), d)
    assert set(syms.table) == {"/R", "/R.totalU", "/R/s", "/R/s.slot"}


# ---------------- 5. Evaluation ----------------
def test_evaluation_values():
    g = compile_file(DC).evaluator.get
    assert g("/DC/Room1/A1", "used").v == 2300
    assert g("/DC/Room1/A1", "machines").v == 3
    assert g("/DC/Room1/A1", "headroom").v == 700
    assert g("/Monitors", "com6Load").v == 87.5          # snapshot.usda에서 읽은 값


def test_usage_reads_snapshot_file(tmp_path):
    r = run(tmp_path, '''
        def Scope "M" {
            custom double load = usage(@./snap.usda@, </Metrics/s1>, "cpuUsage")
        }''', {"snap.usda": 'def Scope "Metrics" { def Scope "s1" { custom double cpuUsage = 42 } }'})
    assert not r.diags.items, r.diags.format()
    assert r.evaluator.get("/M", "load").v == 42


@pytest.mark.parametrize("body,code", [
    ("custom double a = sum(b)\n custom double b = sum(a)", "E401"),
    ('custom double x = usage(</DC/com9>, "cpuUsage")', "E402"),
    ("custom double x = remaining(nothing, 1)", "E403"),
    (('custom double w = 400 (customData = {string unit = "W"})\n'
      ' custom double g = 128 (customData = {string unit = "GB"})\n bool check:ok = fits(w, g)'), "E404"),
    ('custom double x = usage(@./missing.usda@, </M>, "cpuUsage")', "E405"),
])
def test_evaluation_errors(tmp_path, body, code):
    r = run(tmp_path, f'def Xform "DC" {{\n {body}\n}}')
    assert code in codes(r.diags), r.diags.format()


# ---------------- 6. Validation ----------------
def test_baseline_passes():
    r = compile_file(DC)
    assert not r.diags.items, r.diags.format()


def test_whatif_overlap_and_power():
    r = compile_file(WHATIF)
    assert sorted(codes(r.diags)) == ["E301", "E302"]
    msg = r.diags.format()
    assert "com5 (U1-2) and com6 (U2-3)" in msg
    assert "3400 W" in msg


def dc_small(slot=1, height=1, job_cores=8, status="up", target="/DC/R/s1"):
    return f'''
        def Xform "DC" {{
            def Xform "R" {{
                int totalU = 42
                def Xform "s1" {{
                    int slot = {slot}
                    int heightU = {height}
                    int cores = 64
                    int memoryGB = 512
                    string status = "{status}"
                }}
            }}
        }}
        def Scope "Jobs" {{
            def Scope "J" {{ int reqCores = {job_cores}  int reqMemoryGB = 1  rel target = <{target}> }}
        }}
    '''


@pytest.mark.parametrize("kwargs,code", [
    ({"slot": 42, "height": 2}, "E303"),
    ({"job_cores": 80}, "E305"),
    ({"target": "/DC/R"}, "E306"),
    ({"status": "down"}, "E307"),
])
def test_validation_errors(tmp_path, kwargs, code):
    assert code in codes(run(tmp_path, dc_small(**kwargs)).diags)


# ---------------- 7~8. 레코드 리스트 + 최적화 패스 ----------------
def test_constant_folding_pass():
    r = compile_file(DC)
    assert "fold  /DC/Room1/A1.used: sum(...) → 2300" in format_pass_log(r.pass_log)
    assert all(not (rec.op == "ATTR" and type(rec.value).__name__ == "Call") for rec in r.records)


def test_dead_record_elimination(tmp_path):
    text = '''
        def Xform "a" {
            float3 xformOp:translate = (1, 0, 0)
            float3 xformOp:scale = (2, 2, 2)
            uniform token[] xformOpOrder = ["xformOp:translate"]
            token visibility = "inherited"
        }
        over "b" { }
    '''
    r1, r0 = run(tmp_path, text, opt=1), run(tmp_path, text, opt=0)
    assert "xformOp:scale: not listed in xformOpOrder" in format_pass_log(r1.pass_log)
    assert 'visibility = "inherited": same as the fallback' in format_pass_log(r1.pass_log)
    assert "/b: empty 'over'" in format_pass_log(r1.pass_log)
    assert "xformOp:scale" not in r1.flat and "xformOp:scale" in r0.flat
    assert len(r1.records) < len(r0.records)


# ---------------- 9. 백엔드 2개 ----------------
def test_usda_backend():
    r = compile_file(DC)
    flat = r.flat
    assert "sum(" not in flat and "fits(" not in flat and "usage(" not in flat
    assert "double used = 2300" in flat
    assert "bool check:power = 1" in flat
    assert "Result: PASS (0 errors, 0 warnings)" in r.report


def test_usda_output_reparses_cleanly():
    """출력은 확장 문법이 없는 순수 miniUSD이므로 다시 검사해도 오류가 없어야 한다."""
    d = Diagnostics()
    check(parse(compile_file(DC).flat, "flat.usda", d), d)
    assert not d.items, d.format()


def test_obj_backend(tmp_path):
    r = run(tmp_path, '''
        def Xform "World" {
            def Xform "A" {
                float3 xformOp:translate = (2, 0, 0)
                uniform token[] xformOpOrder = ["xformOp:translate"]
                def Mesh "Body" {
                    point3f[] points = [(-1,0,-1), (1,0,-1), (1,0,1), (-1,0,1)]
                    int[] faceVertexCounts = [4]
                    int[] faceVertexIndices = [0, 1, 2, 3]
                }
            }
            def Xform "B" {
                token visibility = "invisible"
                def Cube "Box" { double size = 1 }
            }
        }''')
    assert "o World/A/Body" in r.obj
    assert "o World/B/Box" not in r.obj          # invisible은 자식까지 숨김
    body = r.obj.split("o World/A/Body")[1].splitlines()
    assert body[1] == "v 1.0000 0.0000 -1.0000"  # (-1,0,-1)이 x로 2 이동


def test_obj_slot_placement():
    assert "o DC/Room1/A1/com7/Chassis" in compile_file(DC).obj


def test_plan():
    out = plan(DC, WHATIF)
    assert "draw: 400 → 1500" in out
    assert "used: 2300 → 3400" in out
    assert "2 new error(s)" in out

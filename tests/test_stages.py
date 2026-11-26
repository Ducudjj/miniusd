"""단계별 입력 테스트와 예상 출력 (제안서 3번 항목과 같은 구성).

실행: python -m pytest -q
"""
import os
import textwrap

import pytest

from plenum.ast_nodes import dump_ast
from plenum.compiler import compile_file, compile_text
from plenum.diagnostics import Diagnostics
from plenum.ir import dump_ir, lower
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



# ---------------- 4. IR ----------------
def ir_of(src):
    r = compile_text(textwrap.dedent(src), "t.usda")
    return r.ir, r.diags


def test_ir_record_kinds_and_paths():
    ir, d = ir_of("""
        def Xform "R" (
            references = @./rack.usda@
            variants = { string spec = "gpu" }
        ) {
            int totalU = 42
            def Xform "s" { int slot = 1 }
        }
    """)
    assert not d.errors, d.format()
    got = [(r.op, r.path) for r in ir]
    assert got == [("PRIM", "/R"), ("REF", "/R"), ("VSEL", "/R"),
                   ("ATTR", "/R"), ("PRIM", "/R/s"), ("ATTR", "/R/s")]
    assert ir[0].data == {"specifier": "def", "type": "Xform"}
    assert ir[1].data == {"asset": "./rack.usda", "target": None}
    assert ir[2].data == {"set": "spec", "variant": "gpu"}
    assert ir[3].data["prop"].name == "totalU"


def test_ir_variant_context():
    ir, d = ir_of("""
        def Xform "Server" (
            variantSets = "spec"
        ) {
            variantSet "spec" = {
                "gpu" { double draw = 1500 }
            }
        }
    """)
    assert not d.errors, d.format()
    vset = [r for r in ir if r.op == "VSET"]
    assert len(vset) == 1 and vset[0].data == {"set": "spec", "variant": "gpu"} and vset[0].variant == ()
    attr = [r for r in ir if r.op == "ATTR"][0]
    assert attr.path == "/Server" and attr.variant == (("/Server", "spec", "gpu"),)
    assert "/Server.draw {spec=gpu}" in dump_ir(ir)


def test_ir_keeps_conflicting_opinions():
    """IR은 composition 전 단계라 같은 속성의 opinion을 고르지 않고 모두 남긴다."""
    ir, _ = ir_of("""
        def Xform "a" { custom double v = 1 }
        over "a" { custom double v = 2 }
    """)
    assert [r.data["prop"].value.value for r in ir if r.op == "ATTR"] == [1, 2]


def test_compile_examples_without_errors():
    for name in ["facility.usda", "ops.usda", "jobs.usda", "dc.usda", "whatif.usda",
                 "classes/server.usda", "classes/rack.usda"]:
        r = compile_file(os.path.join(EXAMPLES, name))
        assert not r.diags.errors, (name, r.diags.format())
        assert r.ir


def test_cli_build_writes_ir(tmp_path, capsys):
    from plenum.__main__ import main
    out = tmp_path / "server.ir"
    assert main(["build", os.path.join(EXAMPLES, "classes", "server.usda"), "-o", str(out)]) == 0
    text = out.read_text()
    assert text.startswith("PRIM  /Server")
    assert "VSET  /Server" in text and "{spec=gpu}" in text


def test_cli_build_reports_errors():
    from plenum.__main__ import main
    broken = os.path.join(EXAMPLES, "..", "errors", "broken.usda")
    assert main(["build", broken, "-o", os.devnull]) == 1


# ---------------- Lark 문법 / 파서 ----------------
def test_grammar_builds_as_lalr():
    from plenum.grammar import get_lark
    lark = get_lark()
    assert lark.options.parser == "lalr"
    names = {t.name for t in lark.terminals}
    assert {"IDENT", "NUMBER", "STRING", "ASSET", "PATH", "DEF"} <= names


def test_parse_tree_shape():
    r = compile_text('def Xform "a" { int slot = 1 }', "t.usda")
    assert not r.diags.items
    prim = r.tree.children[0]
    assert prim.data == "prim" and prim.children[0].data == "specifier"
    assert "attribute" in r.tree.pretty()


def test_parser_keeps_completed_item_before_error():
    """오류 토큰 바로 앞에서 끝난 prim/속성은 버리지 않는다."""
    d = Diagnostics()
    layer = parse('def Xform "a" { custom int x = 1 }\n}\ndef Xform "b" {}', "t.usda", d)
    assert d.codes() == ["P001"]
    assert [p.name for p in layer.prims] == ["a", "b"]
    assert layer.prims[0].properties[0].name == "x"


def test_parser_unclosed_blocks_each_reported():
    d = Diagnostics()
    parse('def Xform "a" { variantSet "s" = { "x" { int slot = 1 ', "t.usda", d)
    msgs = [x.message for x in d.items if x.code == "P002"]
    assert len(msgs) == 3
    assert 'variant "x"' in msgs[0] and 'variantSet "s"' in msgs[1] and 'prim "a"' in msgs[2]


def test_lexer_unterminated_asset_and_path():
    assert toks("asset a = @./x.usda")[1].codes() == ["L004"]
    assert toks("rel t = </A/B")[1].codes() == ["L003"]
    t, d = toks("int x = 1.2.3")
    assert d.codes() == ["L005"] and t[-1] == "INT(0)"


def test_cli_emit_tree(capsys):
    from plenum.__main__ import main
    assert main(["emit", "tree", os.path.join(EXAMPLES, "classes", "server.usda")]) == 0
    out = capsys.readouterr().out
    assert out.startswith("start") and "variant_set" in out

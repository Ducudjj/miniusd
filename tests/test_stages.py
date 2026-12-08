"""단계별 단위 테스트. 각 단계 함수를 직접 불러 결과를 확인한다.

실행: python -m pytest -q
"""
import textwrap

import pytest

from plenum.ast_builder import build_ast
from plenum.diagnostics import Diagnostics
from plenum.ir import dump_ir
from plenum.lexer import display, lex
from plenum.parser import Parser
from plenum.semantic import check


def error_codes(d):
    return [x.code for x in d.items]


def toks(src):
    d = Diagnostics()
    return [(t.kind, t.text) for t in display(lex(src, "t.usda", d), src, "t.usda")][:-1], d


def parse(src):
    src = textwrap.dedent(src)
    d = Diagnostics()
    tree = Parser(lex(src, "t.usda", d), "t.usda", d, src).parse_tree()
    return build_ast(tree, "t.usda", d), d


def sem(src):
    layer, d = parse(src)
    assert not d.items, d.format()
    syms = check(layer, d)
    return layer, syms, d


# ---------------- 1. Lexer ----------------
def test_lexer_kind_text_line_col():
    d = Diagnostics()
    src = 'def Server "com5"\n{ int slot = 1 }'
    t = display(lex(src, "t.usda", d), src, "t.usda")
    assert [(x.kind, x.text, x.loc.line, x.loc.col) for x in t[:4]] == [
        ("KW", "def", 1, 1), ("IDENT", "Server", 1, 5), ("STRING", '"com5"', 1, 12), ("PUNCT", "{", 2, 1)]
    assert t[-1].kind == "EOF"


def test_lexer_values_and_namespaced_name():
    t, d = toks('bool check:power = fits(usage(</DC/A1>, "draw"), 1.5) @./rack.usda@')
    assert ("IDENT", "check:power") in t and ("PATH", "</DC/A1>") in t
    assert ("FLOAT", "1.5") in t and ("ASSET", "@./rack.usda@") in t
    assert not d.items


@pytest.mark.parametrize("src,code", [
    ('string status = "up', "LEX001"), ('string doc = """never closed', "LEX001"),
    ("int slot = 3$", "LEX002"), ("rel t = </A/B", "LEX003"),
    ("asset a = @./x.usda", "LEX004"), ("double x = 1.2.3", "LEX005"),
])
def test_lexer_errors(src, code):
    assert error_codes(toks(src)[1]) == [code]


def test_lexer_keeps_going_after_error():
    t, d = toks('int a = 1$\nint b = 2')
    assert error_codes(d) == ["LEX002"] and ("IDENT", "b") in t


# ---------------- 2. Parser ----------------
def test_parser_builds_ast():
    layer, d = parse('''
        def Server "com5" (
            references = @./classes/server.usda@
            variants = { string spec = "cpu" }
        )
        {
            int slot = 1
        }
    ''')
    assert not d.items
    p = layer.prims[0]
    assert (p.specifier, p.type_name, p.name) == ("def", "Server", "com5")
    assert p.references[0].asset == "./classes/server.usda"
    assert p.variant_selections["spec"][0] == "cpu"
    assert p.properties[0].name == "slot"


def test_parser_nesting_and_call_inside_call():
    layer, d = parse('def Room "R" { def Rack "A" { bool check:p = fits(sum(children.draw), 10) '
                     'def Server "s" { int slot = 1 } } }')
    assert not d.items
    rack = layer.prims[0].children[0]
    call = rack.properties[0].value
    assert call.func == "fits" and call.args[0].func == "sum" and call.args[0].args[0].attr == "draw"
    assert rack.children[0].name == "s"


def test_parser_recovers_and_keeps_going():
    layer, d = parse('''
        def Server "com5" {
            int slot = = 1
            int heightU = 1
        }
        def Server "com6" { int slot = 2 }
    ''')
    assert error_codes(d) == ["SYN001"]
    assert [p.name for p in layer.prims] == ["com5", "com6"]
    assert [p.name for p in layer.prims[0].properties] == ["heightU"]


def test_parser_unclosed_blocks_each_reported():
    _, d = parse('def Server "a" { variantSet "s" = { "x" { int slot = 1 ')
    msgs = [x.message for x in d.items if x.code == "SYN002"]
    assert len(msgs) == 3
    assert 'variant "x"' in msgs[0] and 'variantSet "s"' in msgs[1] and 'prim "a"' in msgs[2]


@pytest.mark.parametrize("src,msg", [
    ('def Server "s" { custom 5 }', "expected name or 'rel', got int '5'"),
    ('def Job "j" { rel target = 5 }', "expected '[' or prim path like </A/B>, got int '5'"),
    ('def Rack "A" { bool check:p = fits(1 2) }', "expected ')' or ',', got int '2'"),
])
def test_parser_error_messages(src, msg):
    _, d = parse(src)
    assert error_codes(d) == ["SYN001"] and msg in d.items[0].message


@pytest.mark.parametrize("src", [
    'def Rack "A" ( references = "rack.usda" ) {}',
    'def Rack "A" { custom string f = @./x.usda@</B> }',
    'def Server "s" ( variants = "gpu" ) {}',
    'def Server "s" ( variants = { string spec = 1 } ) {}',
    'def Server "s" ( variantSets = 1 ) {}',
    '( subLayers = @./a.usda@ )\ndef Rack "A" {}',
    '( subLayers = [1] )\ndef Rack "A" {}',
    '( defaultPrim = 1 )\ndef Rack "A" {}',
])
def test_parser_bad_metadata(src):
    """메타데이터 값의 모양이 틀리면 SYN005, 그 항목만 버리고 계속한다."""
    assert error_codes(parse(src)[1]) == ["SYN005"]


def test_general_usd_syntax_is_gone():
    """데이터센터 언어로 줄이면서 뺀 USD 문법: uniform, 배열 타입, 튜플, listop."""
    for src in ('def Rack "A" { uniform int totalU = 1 }', 'def Rack "A" { int[] x = [1] }',
                'def Rack "A" { custom double x = (0, 0, 0) }', 'def Rack "A" ( prepend variantSets = "s" ) {}'):
        assert "SYN001" in error_codes(parse(src)[1]), src


# ---------------- 3. Semantic analysis ----------------
@pytest.mark.parametrize("src,code", [
    ('def Switch "s" {}', "SEM101"),
    ('def "a" {}', "SEM102"),
    ('def Rack "r" { def Server "s" {} def Server "s" {} }', "SEM103"),
    ('def Server "s" { int slot = 1  int slot = 2 }', "SEM104"),
    ('def Rack "r" { bool check:p = fits(nope, 1) }', "SEM105"),
    ('def Rack "r" { int slott = 1 }', "SEM106"),
    ('def Room "r" { def Server "s" {} }', "SEM107"),
    ('def Group "g" { def Datacenter "d" {} def Rack "r" { def Rack "x" {} } }', "SEM107"),
    ('def Server "s" { float draw = 1 }', "SEM201"),
    ('def Server "s" { int draw = 1 }', "SEM202"),
    ('def Server "s" { int cores = "many" }', "SEM203"),
    ('def Rack "r" { int machines = sum(children.slot) }', "SEM203"),
    ('def Server "s" { int slot = -1 }', "SEM204"),
    ('def Server "s" { double draw = -5 }', "SEM204"),
    ('def Server "s" { string status = "off" }', "SEM205"),
    ('def Job "j" { rel target = <A/B> }', "SEM206"),
    ('def Rack "r" { double used = avg(children.draw) }', "SEM301"),
    ('def Rack "r" { double used = sum(children.draw, 1) }', "SEM302"),
    ('def Rack "r" { double used = sum(parent.draw) }', "SEM303"),
    ('def Rack "r" { double used = remaining("a", 1) }', "SEM303"),
    ('def Group "g" { custom double x = usage("A", "b") }', "SEM303"),
    ('def Group "g" { custom double x = usage(</A>, 5) }', "SEM303"),
    ('def Rack "r" { double totalU2 = 1  double used = totalU }', "SEM304"),
])
def test_semantic_errors(src, code):
    layer, d = parse(src)
    check(layer, d)
    assert code in error_codes(d), d.format()


def test_symbol_table_over_paths():
    _, syms, d = sem('def Rack "R" { int totalU = 42  def Server "s" { int slot = 1 } }')
    assert not d.items
    assert list(syms.table) == ["/R", "/R.totalU", "/R/s", "/R/s.slot"]


def test_names_resolve_to_declarations_even_later_ones():
    layer, _, d = sem('def Rack "R" { bool check:p = fits(used, powerLimit)  double used = 1  double powerLimit = 2 }')
    assert not d.items
    a, b = layer.prims[0].properties[0].value.args
    assert (a.decl.path, a.decl.type_name, b.decl.path) == ("/R.used", "double", "/R.powerLimit")


def test_names_in_variant_look_in_variant_then_prim():
    layer, _, d = sem('''
        def Server "S" ( variantSets = "spec" ) {
            double cpuUsage = 1
            variantSet "spec" = { "gpu" { double draw = 2  custom double x = remaining(draw, cpuUsage) } }
        }''')
    assert not d.items
    x = layer.prims[0].variant_sets[0].variants[0].properties[1]
    assert x.path == "/S{spec=gpu}.x"
    assert [a.decl.path for a in x.value.args] == ["/S{spec=gpu}.draw", "/S.cpuUsage"]


def test_unknown_name_in_over_or_referencing_prim_is_external():
    layer, _, d = sem('over "A1" { bool check:p = fits(used, powerLimit) }')
    assert not d.items and all(a.external for a in layer.prims[0].properties[0].value.args)


def test_custom_attribute_and_over_are_allowed():
    assert not sem('def Group "g" { custom double myValue = 1 }  over "DC" { int totalU = 3 }')[2].items


RACK = 'def Rack "A" {{ int totalU = 4  {} }}'
SRV = 'def Server "{}" {{ {} }}'


def codes(src):
    return error_codes(sem(src)[2])


@pytest.mark.parametrize("servers,want", [
    ([SRV.format("a", "int slot = 1"), SRV.format("b", "int slot = 2")], []),
    ([SRV.format("a", "int slot = 1  int heightU = 2"), SRV.format("b", "int slot = 2")], ["SEM501"]),
    ([SRV.format("a", "int slot = 3"), SRV.format("b", "int slot = 3")], ["SEM501"]),
    ([SRV.format("a", "int slot = 4")], []),
    ([SRV.format("a", "int slot = 4  int heightU = 2")], ["SEM502"]),
    ([SRV.format("a", "int slot = 5")], ["SEM502"]),
])
def test_rack_slot_rules(servers, want):
    assert codes(RACK.format(" ".join(servers))) == want


def test_rack_rules_skip_unknown_values():
    # heightU를 모르면 1로 본다 (references로 온 서버): 2와 3은 안 겹친다
    assert codes('over "A" { def Server "a" ( references = @s.usda@ ) { int slot = 2 } '
                 'def Server "b" ( references = @s.usda@ ) { int slot = 3 } }') == []
    # totalU를 모르면 높이 검사는 하지 않지만 겹침은 검사한다
    assert codes('over "A" { def Server "a" { int slot = 99 } def Server "b" { int slot = 99 } }') == ["SEM501"]
    # 슬롯이 함수 호출이거나 variant 안에 있으면 모르는 값
    assert codes('def Rack "A" { int totalU = 1  def Server "a" ( variantSets = "v" ) '
                 '{ variantSet "v" = { "x" { int slot = 5 } } } }') == []


def test_rules_run_only_without_other_semantic_errors():
    assert codes('def Rack "A" { int totalU = 1  def Server "a" { int slot = 2  int cores = "x" } }') == ["SEM203"]


@pytest.mark.parametrize("target,want", [
    ("</R/A/s>", []),
    ("</R/A>", ["SEM503"]),
    ("</R/A.totalU>", ["SEM503"]),
    ("</Elsewhere/s>", []),                      # 다른 파일에 있을 수 있다
    ("[</R/A/s>, </R>]", ["SEM503"]),
])
def test_job_target_rule(target, want):
    src = ('def Room "R" { def Rack "A" { int totalU = 4  def Server "s" { int slot = 1 } } } '
           f'def Group "G" {{ def Job "j" {{ rel target = {target} }} }}')
    assert codes(src) == want


def test_custom_relationship_is_allowed():
    assert not sem('def Server "S1" { custom rel backupOf = </S2> }  def Server "S2" {}')[2].items
    _, _, d = sem('def Server "S1" { rel backupOf = </S2> }  def Server "S2" {}')
    assert [i.code for i in d.items] == ["SEM106"]


# ---------------- 4. IR (annotated AST) ----------------
def ir_of(src):
    layer, _, d = sem(src)
    assert not d.items, d.format()
    return dump_ir(layer)


def test_ir_resolves_names_and_types():
    out = ir_of('def Rack "A1" { double powerLimit = 3000  double used = sum(children.draw)\n'
                'double headroom = remaining(used, powerLimit) }')
    assert "Attr /A1.powerLimit : double = 3000.0 (int -> double)" in out
    assert "Attr /A1.used : double = sum(/A1/*.draw):double" in out
    assert "remaining(/A1.used:double, /A1.powerLimit:double):double" in out


def test_ir_int_result_into_double_is_cast():
    out = ir_of('def Rack "A1" { double used = count(children.slot) }')
    assert "count(/A1/*.slot):int (int -> double)" in out


def test_ir_variants_references_and_rel():
    out = ir_of('''
        def Server "S" ( variantSets = "spec"  references = @./base.usda@</Base> ) {
            variantSet "spec" = { "gpu" { double draw = 1500 (customData = {string unit = "W"}) } }
        }
        def Job "j" { rel target = </S> }''')
    assert "ref @./base.usda@</Base>" in out
    assert 'VariantSet "spec"' in out and "Attr /S{spec=gpu}.draw : double = 1500.0 [W]" in out
    assert "Rel /j.target -> </S>" in out


def test_ir_prints_bool_and_list_values():
    out = ir_of('def Server "s" { custom bool spare = true  custom bool on = 1 }\n'
                'def Job "j" { rel target = [</A/s1>, </A/s2>] }')
    assert "Attr /s.spare : bool = true custom" in out
    assert "Attr /s.on : bool = true (int -> bool) custom" in out     # 0/1은 bool로 바뀐다
    assert "Rel /j.target -> [</A/s1>, </A/s2>]" in out


def test_compiler_bug_exits_with_1(monkeypatch, capsys):
    """컴파일러 자체가 깨지면 traceback 대신 한 줄 메시지와 종료 코드 1."""
    import plenum.__main__ as cli

    def broken(path, phase):
        raise ValueError("boom")
    monkeypatch.setattr(cli, "run", broken)
    assert cli.main(["--phase", "ir", "x.usda"]) == 1
    assert "internal compiler error: ValueError: boom" in capsys.readouterr().err

"""3단계의 마지막 패스: 데이터센터 규칙 (정적 검사)

이름과 타입 검사가 오류 없이 끝난 다음에 돈다. 문법도 타입도 맞지만 데이터센터로서 말이 안 되는 구성을 찾는다.
함수는 계산하지 않으므로 '이 파일에 숫자로 적힌 값'만 본다.

    SEM501  같은 랙 안에서 서버 슬롯이 겹침           com5 (U1-2)와 com6 (U2-3)
    SEM502  서버가 랙 높이를 넘음                     slot 41 + heightU 2 > totalU 42
    SEM503  작업(Job)의 target이 서버가 아님          rel target = </DC/Room1/A1> (Rack)

확실히 틀린 것만 오류로 낸다. 모르는 값은 건너뛴다.
  - 값이 함수 호출이거나, 이 prim에 적혀 있지 않으면(references로 다른 파일에서 올 수 있음) 모르는 값이다.
  - heightU를 모르면 가장 작은 값 1로 본다. 1U로 쳐도 겹치면 실제로도 반드시 겹친다.
  - variant 안의 값과 prim은 어느 variant가 선택될지 몰라서 보지 않는다.
  - target이 이 파일에 없으면 다른 파일에 있을 수 있으므로 건너뛴다 (파일 하나만 컴파일하므로).
"""
from .ast_nodes import Layer, Literal, PrimSpec
from .diagnostics import Diagnostics


def literal_int(prim: PrimSpec, name: str):
    """prim에 정수 리터럴로 적힌 속성 (값, 속성). 없거나 함수 호출이면 (None, None)."""
    for pr in prim.properties:
        if pr.name == name and isinstance(pr.value, Literal) and pr.value.kind == "int":
            return pr.value.value, pr
    return None, None


def walk(prims):
    for p in prims:
        yield p
        yield from walk(p.children)


def span(start, height):
    end = start + height - 1
    return f"U{start}" if start == end else f"U{start}-{end}"


def check_rack(rack: PrimSpec, diags: Diagnostics):
    """rack 바로 아래 서버들의 슬롯. rack은 def Rack이거나 over "A1"처럼 타입을 모르는 prim."""
    total, _ = literal_int(rack, "totalU")
    placed = []                                     # (서버, 시작 슬롯, 높이, slot 속성)
    for s in rack.children:
        if s.type_name != "Server":
            continue
        slot, prop = literal_int(s, "slot")
        if slot is None:
            continue
        height, _ = literal_int(s, "heightU")
        placed.append((s, slot, height or 1, prop))
    for s, slot, height, prop in placed:
        if total is not None and slot + height - 1 > total:
            diags.error("SEM502", f"{s.name} ({span(slot, height)}) does not fit in rack {rack.name} "
                                  f"({total}U)", prop.loc)
    for i, (s1, a1, h1, _) in enumerate(placed):
        for s2, a2, h2, prop in placed[i + 1:]:
            if a1 <= a2 + h2 - 1 and a2 <= a1 + h1 - 1:
                diags.error("SEM501", f"slot overlap in rack {rack.name}: {s1.name} ({span(a1, h1)}) "
                                      f"and {s2.name} ({span(a2, h2)})", prop.loc)


def check_job(job: PrimSpec, symbols, diags: Diagnostics):
    for pr in job.properties:
        if pr.name != "target" or not pr.is_rel or pr.value is None:
            continue
        targets = pr.value.value if pr.value.kind == "list" else [pr.value]
        for t in targets:
            sym = symbols.lookup(t.value)
            if sym is None:
                continue                            # 다른 파일에 있을 수 있다
            what = f"a {sym.type_name}" if sym.kind == "prim" else "an attribute"
            if sym.kind != "prim" or sym.type_name != "Server":
                diags.error("SEM503", f"job '{job.name}' targets <{t.value}>, which is {what}, not a Server",
                            t.loc)


def check_rules(layer: Layer, symbols, diags: Diagnostics):
    for p in walk(layer.prims):
        if p.type_name in ("Rack", None):
            check_rack(p, diags)
        elif p.type_name == "Job":
            check_job(p, symbols, diags)

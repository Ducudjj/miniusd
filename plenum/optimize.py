"""8단계: 최적화 패스 2개 (레코드 리스트 위에서 동작)

패스 1. 상수 접기 (Constant Folding)
    함수 호출식을 6단계에서 계산한 값으로 바꾼다.
        ATTR /DC/Room1/A1.used  double sum(children.draw)   →   double 2300
    C 컴파일러가 x = 3 * 4 를 x = 12 로 바꾸는 것과 같다.
    모든 내장함수가 순수 함수라서 컴파일 시점에 계산해도 결과가 같다는 점이 근거.

패스 2. 죽은 레코드 제거 (Dead Record Elimination) - C의 dead code elimination에 해당
    결과 장면에 아무 영향이 없는 레코드를 지운다.
      a) 쓰이지 않는 변환: xformOpOrder에 없는 xformOp:* 속성
         (USD는 xformOpOrder에 있는 op만 적용하므로, 없는 op는 '써 놓고 안 쓰는 값' = dead store)
      b) 기본값과 같은 속성: visibility = "inherited", purpose = "default"
         (써도 안 써도 결과가 같음)
      c) 값 없이 선언만 된 속성
      d) 내용이 없는 over prim (속성도 자식도 없음)
    d)는 자식을 지우면 부모가 새로 비게 될 수 있으므로 변화가 없을 때까지 반복한다.

수업 자료의 'Unused parts: No dead code: every opinion contributes'는 composition 이전
(opinion 단계) 이야기다. 합성이 끝난 레코드에는 위처럼 결과에 영향 없는 레코드가 생길 수 있다.
"""
from .ast_nodes import Call, Literal
from .diagnostics import Diagnostics
from .evaluate import Evaluator

FALLBACKS = {"visibility": "inherited", "purpose": "default"}


def py_to_literal(v, type_name, loc):
    if isinstance(v, bool) or type_name == "bool":
        return Literal("bool", bool(v), loc)
    if type_name == "int":
        return Literal("int", int(round(v)), loc)
    if isinstance(v, (int, float)):
        return Literal("float", float(v), loc)
    if isinstance(v, str):
        return Literal("string", v, loc)
    return Literal("string", str(v), loc)


def constant_folding(records, ev: Evaluator):
    out, log = [], []
    for r in records:
        if r.op == "ATTR" and isinstance(r.value, Call):
            v = ev.get(r.path, r.name)
            if v is None:
                log.append(f"drop  {r.path}.{r.name} (could not be evaluated)")
                continue
            new = py_to_literal(v.v, r.type_name, r.value.loc)
            log.append(f"fold  {r.path}.{r.name}: {r.value.func}(...) → {v.v}")
            r = type(r)(**{**r.__dict__, "value": new})
        out.append(r)
    return out, log


def dead_record_elimination(records):
    log = []
    # 각 prim의 xformOpOrder 목록
    order = {}
    for r in records:
        if r.op == "ATTR" and r.name == "xformOpOrder" and isinstance(r.value, Literal):
            order[r.path] = {x.value for x in r.value.value}

    kept = []
    for r in records:
        if r.op == "ATTR":
            if r.value is None:
                log.append(f"dead  {r.path}.{r.name}: declared without a value")
                continue
            if r.name.startswith("xformOp:") and r.name not in order.get(r.path, set()):
                log.append(f"dead  {r.path}.{r.name}: not listed in xformOpOrder, so USD never applies it")
                continue
            fb = FALLBACKS.get(r.name)
            if fb is not None and isinstance(r.value, Literal) and r.value.value == fb:
                log.append(f"dead  {r.path}.{r.name} = \"{fb}\": same as the fallback value")
                continue
        kept.append(r)

    # 빈 over prim 제거 (반복)
    while True:
        has_content = set()
        for r in kept:
            if r.op == "ATTR":
                has_content.add(r.path)
            else:
                parent = r.path.rsplit("/", 1)[0]
                if parent:
                    has_content.add(parent)
        empty = {r.path for r in kept if r.op == "PRIM" and r.specifier == "over" and r.path not in has_content}
        if not empty:
            break
        for p in sorted(empty):
            log.append(f"dead  {p}: empty 'over' with no attributes or children")
        kept = [r for r in kept if not (r.op == "PRIM" and r.path in empty)]
    return kept, log


def run_passes(records, ev: Evaluator, level: int = 1):
    """level 0: 상수 접기만 (출력이 순수 USD가 되려면 반드시 필요)
       level 1: 상수 접기 + 죽은 레코드 제거"""
    report = []
    before = len(records)
    records, log1 = constant_folding(records, ev)
    report.append(("Pass 1: constant folding", log1))
    if level >= 1:
        records, log2 = dead_record_elimination(records)
        report.append(("Pass 2: dead record elimination", log2))
    return records, report, (before, len(records))


def format_pass_report(report, sizes) -> str:
    lines = []
    for title, log in report:
        lines.append(f"{title}: {len(log)} change(s)")
        lines.extend(f"    {x}" for x in log)
    lines.append(f"Records: {sizes[0]} → {sizes[1]}")
    return "\n".join(lines)

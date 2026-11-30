"""6단계: 데이터센터 규칙 검사

계산까지 끝난 장면 트리를 보고 데이터센터 규칙 위반을 찾는다.
어떤 prim이 무엇인지는 '가진 속성'으로 판단한다.
  랙   : totalU 속성이 있음
  장비 : slot 속성이 있음 (heightU가 없으면 1U)
  작업 : target 관계(rel)와 reqCores 속성이 있음

  E301 같은 랙 안에서 장비 슬롯이 겹침
  E302 check:* 속성이 거짓 (파일에 적은 규칙, 예: check:power = fits(used, powerLimit))
  E303 장비가 랙 높이를 넘음
  E305 한 서버에 배정된 작업들의 요구량 합이 서버 사양을 넘음
  E306 작업의 target이 서버가 아님
  E307 다운된 서버에 작업이 배정됨
"""
from .ast_nodes import Call, Name, expr_to_str


def num(v):
    return int(v) if isinstance(v, float) and v == int(v) else v


def short(path):
    return path.rsplit("/", 1)[-1]


def validate(stage, ev, diags):
    for prim in stage.walk():
        if "totalU" in prim.resolved:
            check_rack(prim, ev, diags)
        for name in prim.resolved:
            if name.startswith("check:"):
                check_rule(prim, name, ev, diags)
    check_jobs(stage, ev, diags)


def check_rack(rack, ev, diags):
    total = ev.get(rack.path, "totalU").v
    machines = []                                      # (경로, 시작 슬롯, 높이)
    for c in rack.children:
        slot = ev.get(c, "slot")
        if slot is not None:
            height = ev.get(c, "heightU")
            machines.append((c, slot.v, height.v if height else 1, slot.opinion.loc))
    for path, s, h, loc in machines:
        if s + h - 1 > total:
            diags.error("E303", f"{short(path)} (U{s}-{s + h - 1}) exceeds rack height {total}U of {rack.path}", loc)
    for i, (p1, s1, h1, _) in enumerate(machines):
        for p2, s2, h2, loc in machines[i + 1:]:
            if s1 <= s2 + h2 - 1 and s2 <= s1 + h1 - 1:
                diags.error("E301", f"slot overlap in {short(rack.path)}: {short(p1)} (U{s1}-{s1 + h1 - 1}) "
                                    f"and {short(p2)} (U{s2}-{s2 + h2 - 1})", loc)


def check_rule(prim, name, ev, diags):
    v = ev.get(prim.path, name)
    if v is None or v.v is not False:
        return
    expr = prim.resolved[name].value
    values = []                                        # 판단에 쓰인 값: used = 3400, powerLimit = 3000
    if isinstance(expr, Call):
        for arg in expr.args:
            if isinstance(arg, Name) and ev.get(prim.path, arg.name) is not None:
                values.append(f"{arg.name} = {num(ev.get(prim.path, arg.name).v)}")
    why = f" with {', '.join(values)}" if values else ""
    diags.error("E302", f"check '{name[6:]}' failed at <{prim.path}>: {expr_to_str(expr)}{why}",
                prim.resolved[name].loc)


def check_jobs(stage, ev, diags):
    load = {}                                          # 서버 경로 -> [(작업 경로, 코어, 메모리)]
    for prim in stage.walk():
        if "target" not in prim.resolved or "reqCores" not in prim.resolved:
            continue
        rel = prim.resolved["target"]
        target = rel.value.value if rel.value is not None else None
        server = stage.prims.get(target)
        if server is None or "cores" not in server.resolved:
            diags.error("E306", f"job '{short(prim.path)}' targets <{target}>, which is not a machine", rel.loc)
            continue
        status = ev.get(target, "status")
        if status is not None and status.v == "down":
            diags.error("E307", f"job '{short(prim.path)}' is assigned to {short(target)}, which is down", rel.loc)
        mem = ev.get(prim.path, "reqMemoryGB")
        load.setdefault(target, []).append((prim, ev.get(prim.path, "reqCores").v, mem.v if mem else 0))
    for target, jobs in load.items():
        for what, idx, attr in (("cpu", 1, "cores"), ("memory", 2, "memoryGB")):
            cap = ev.get(target, attr)
            need = sum(j[idx] for j in jobs)
            if cap is not None and need > cap.v:
                diags.error("E305", f"{short(target)} overloaded: {what} {num(need)}/{num(cap.v)}",
                            jobs[-1][0].resolved["target"].loc)

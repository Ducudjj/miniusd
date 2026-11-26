"""검증 보고서 (사람이 읽는 요약)

랙별 전력·슬롯 사용량, 서버 목록, check 결과, 작업 배정을 표로 정리한다.
.usda / .obj 백엔드와 달리 stage를 직접 읽는다 (원래 variant 선택 같은 정보도 보여주기 위해).
"""
from .compose import Stage
from .diagnostics import Diagnostics
from .evaluate import Evaluator
from .validate import fmt, short


def report(stage: Stage, ev: Evaluator, diags: Diagnostics, layer_stack) -> str:
    g = ev.get
    out = [f"Plenum validation report: {stage.root_file}", ""]
    out.append("Layer stack (strong → weak within subLayers):")
    for name, cat in layer_stack:
        out.append(f"  {cat:<9} {name}")

    racks = [p for p in stage.walk() if "totalU" in p.resolved]
    if racks:
        out += ["", "Racks:"]
        for r in racks:
            used, lim, tot = g(r.path, "used"), g(r.path, "powerLimit"), g(r.path, "totalU")
            ms = [c for c in r.children if "slot" in stage.prims[c].resolved]
            u = sum(int(g(c, "heightU").v) if g(c, "heightU") else 1 for c in ms)
            power = f"power {fmt(used.v)}/{fmt(lim.v, lim.unit)}" if used and lim else "power ?"
            out.append(f"  {r.path:<18} {power:<22} slots {u}/{fmt(tot.v)}U   machines {len(ms)}")
            for c in ms:
                p = stage.prims[c]
                sel = ", ".join(f"{s}={v}" for s, v in p.selected.items())
                st = g(c, "status")
                slot, h = g(c, "slot"), g(c, "heightU")
                hh = int(h.v) if h else 1
                out.append(f"    {short(c):<8} {sel:<10} U{fmt(slot.v)}-{int(slot.v) + hh - 1:<4} "
                           f"draw {fmt(g(c, 'draw').v) if g(c, 'draw') else '?':<6} "
                           f"cores {fmt(g(c, 'cores').v) if g(c, 'cores') else '?':<4} "
                           f"status {st.v if st else '?'}")

    checks = [(p, n) for p in stage.walk() for n in p.resolved if n.startswith("check:")]
    if checks:
        out += ["", "Checks:"]
        for p, n in checks:
            v = g(p.path, n)
            mark = "ok  " if v and v.v is True else ("FAIL" if v else "?   ")
            out.append(f"  {mark} {p.path}.{n}")

    jobs = [p for p in stage.walk() if "target" in p.resolved and "reqCores" in p.resolved]
    if jobs:
        out += ["", "Jobs:"]
        for j in jobs:
            t = j.resolved["target"].value
            rc, rm = g(j.path, "reqCores"), g(j.path, "reqMemoryGB")
            out.append(f"  {short(j.path):<10} → {t.value if t else '?':<22} cores {fmt(rc.v) if rc else 0:<4} "
                       f"memory {fmt(rm.v) if rm else 0} GB")

    ne, nw = len(diags.errors), len(diags.warnings)
    out += ["", f"Result: {'PASS' if ne == 0 else 'FAIL'} ({ne} errors, {nw} warnings)"]
    return "\n".join(out) + "\n"

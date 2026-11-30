"""6단계: 도메인 검증 (데이터센터 규칙)

계산까지 끝난 장면 트리를 보고 데이터센터 규칙 위반을 찾는다.

어떤 prim이 무엇인지는 '가진 속성'으로 판단한다 (duck typing).
  랙(rack)   : totalU 속성이 있음
  장비(machine): slot 속성이 있음 (heightU 없으면 1U)
  작업(job)  : target 관계(rel)와 reqCores / reqMemoryGB 속성이 있음

검사 항목
  E301 같은 랙 안에서 장비 슬롯이 겹침
  E302 check:* 속성이 거짓 (사용자가 파일에 적은 규칙, 예: check:power)
  E303 장비가 랙 높이를 넘음
  E305 한 서버에 배정된 작업들의 요구량 합이 서버 사양을 넘음
  E306 작업의 target이 없거나 서버가 아님
  E307 다운된 서버에 작업이 배정됨
오류마다 원인이 된 값과 그 값이 적힌 파일·줄을 함께 보여준다.
"""
from .ast_nodes import Call, Name, expr_to_str
from .diagnostics import Diagnostics
from .evaluate import Evaluator
from .scene import Stage


def fmt(v, unit=None):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, float) and v == int(v):
        v = int(v)
    return f"{v} {unit}" if unit else f"{v}"


def short(path):
    return path.rsplit("/", 1)[-1]


class Validator:
    def __init__(self, stage: Stage, ev: Evaluator, diags: Diagnostics):
        self.stage = stage
        self.ev = ev
        self.diags = diags

    def val(self, path, name):
        return self.ev.get(path, name)

    def run(self):
        for prim in self.stage.walk():
            if "totalU" in prim.resolved:
                self.check_rack(prim)
        for prim in self.stage.walk():
            for name in prim.resolved:
                if name.startswith("check:"):
                    self.check_rule(prim, name)
        self.check_jobs()

    # --- 랙 슬롯 ---
    def machines_in(self, rack):
        out = []
        for c in rack.children:
            s, h = self.val(c, "slot"), self.val(c, "heightU")
            if s is not None:
                out.append((c, int(s.v), int(h.v) if h else 1, h))
        return out

    def check_rack(self, rack):
        total = self.val(rack.path, "totalU")
        if total is None:
            return
        ms = self.machines_in(rack)
        for path, slot, h, hv in ms:
            if slot + h - 1 > total.v:
                self.diags.error("E303", f"{short(path)} (U{slot}-{slot + h - 1}) exceeds rack height "
                                         f"{total.v}U of {rack.path}", self.val(path, "slot").opinion.loc,
                                 self.height_notes(path, hv))
        for i, (p1, s1, h1, hv1) in enumerate(ms):
            for p2, s2, h2, hv2 in ms[i + 1:]:
                if s1 <= s2 + h2 - 1 and s2 <= s1 + h1 - 1:
                    later = self.val(p2, "slot").opinion.loc
                    self.diags.error("E301", f"slot overlap in {short(rack.path)}: {short(p1)} (U{s1}-{s1 + h1 - 1}) "
                                             f"and {short(p2)} (U{s2}-{s2 + h2 - 1})", later,
                                     self.height_notes(p1, hv1) + self.height_notes(p2, hv2))

    def height_notes(self, path, hv):
        if hv is None:
            return [f"{short(path)} heightU = 1 (default)"]
        return [f"{short(path)} heightU = {hv.v} ← {hv.opinion.source()}"]

    # --- 사용자 규칙 check:* ---
    def check_rule(self, prim, name):
        v = self.val(prim.path, name)
        if v is None or v.v is not False:
            return
        op = prim.resolved[name]
        expr = op.value
        notes, values = [], []
        if isinstance(expr, Call):
            for arg in expr.args:
                if isinstance(arg, Name):
                    av = self.val(prim.path, arg.name)
                    if av is None:
                        continue
                    values.append(f"{arg.name} = {fmt(av.v, av.unit)}")
                    src = av.opinion.prop.value
                    how = f" = {expr_to_str(src)}" if isinstance(src, Call) else ""
                    notes.append(f"{arg.name}{how} = {fmt(av.v, av.unit)}  ← {av.opinion.source()}")
                    for cpath, cv in av.trace:
                        notes.append(f"    {short(cpath):<8} {fmt(cv.v, cv.unit):<10} ← {cv.opinion.source()}")
        why = f" with {', '.join(values)}" if values else ""
        self.diags.error("E302", f"check '{name[6:]}' failed at <{prim.path}>: {expr_to_str(expr)}{why}",
                         op.loc, notes)

    # --- 작업 배정 ---
    def check_jobs(self):
        load = {}   # 서버 경로 -> [(작업 경로, cores, mem)]
        for prim in self.stage.walk():
            if "target" not in prim.resolved or "reqCores" not in prim.resolved:
                continue
            t = prim.resolved["target"]
            tpath = t.value.value if t.value is not None else None
            server = self.stage.prims.get(tpath)
            if server is None or "cores" not in server.resolved:
                why = "does not exist" if server is None else "is not a machine (no 'cores')"
                self.diags.error("E306", f"job '{short(prim.path)}' targets <{tpath}>, which {why}", t.loc)
                continue
            status = self.val(tpath, "status")
            if status is not None and status.v == "down":
                self.diags.error("E307", f"job '{short(prim.path)}' is assigned to {short(tpath)}, "
                                         f"which is down", t.loc, [f"status = \"down\" ← {status.opinion.source()}"])
            rc, rm = self.val(prim.path, "reqCores"), self.val(prim.path, "reqMemoryGB")
            load.setdefault(tpath, []).append((prim.path, rc.v if rc else 0, rm.v if rm else 0))
        for tpath, jobs in load.items():
            for res, idx, attr in (("cpu", 1, "cores"), ("memory", 2, "memoryGB")):
                cap = self.val(tpath, attr)
                used = sum(j[idx] for j in jobs)
                if cap is not None and used > cap.v:
                    unit = cap.unit or ("cores" if res == "cpu" else "")
                    notes = [f"{short(j[0])} needs {fmt(j[idx])}" for j in jobs]
                    notes.append(f"{short(tpath)} {attr} = {fmt(cap.v)} ← {cap.opinion.source()}")
                    self.diags.error("E305", f"{short(tpath)} overloaded: {res} {fmt(used)}/{fmt(cap.v, unit)}",
                                     self.stage.prims[jobs[-1][0]].resolved["target"].loc, notes)


def validate(stage, ev, diags):
    Validator(stage, ev, diags).run()

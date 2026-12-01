"""Resolve explicitly named journey stages to candidate program items, without adding edges."""

import re


def route_stages(routes, spaces, site):
    def step(label, names=(), department=None):
        ids = [s["id"] for s in spaces if (not department or s["department"] == department)
               and any(re.search(pattern, s["name"]) for pattern in names)]
        return dict(activity=label, candidate_space_ids=ids)

    def entrance(label, token):
        return dict(activity=label, site_entry_ids=[e["id"] for e in site["entries"] if token in e["name"]])

    def department(room):
        return next((s["department"] for s in spaces if room in s["name"]), None)

    clinic = department("内科诊室")
    child = department("儿科诊室")
    er = department("抢救室")
    for route in routes:
        text = route["instructions"]
        # Stages are recorded only for recognized scenarios. The verbatim instruction is always retained.
        if all(s in text for s in ("南侧入院", "候诊", "采血", "回原诊室", "缴费取药")):
            consult = step("诊察", ("内科诊室", "外科诊室", "全科诊室"), clinic)
            route["paths"] = [dict(name="检验后返回原诊室", steps=[
                entrance("从南侧入院", "门诊"), step("报到", ("挂号",)), step("候诊", ("候诊",), clinic),
                dict(consult, stage_id="first_consultation"), step("采血", ("^采血室",)),
                dict(activity="复诊", same_instance_as="first_consultation"), step("缴费", ("收费",)),
                step("取药", ("门诊发药",)), dict(activity="离院")])]
        elif all(s in text for s in ("儿科预检", "常规候诊", "独立候诊")):
            common = [entrance("南侧前场", "门诊"), step("儿科预检", ("预检",), child)]
            route["paths"] = [dict(name=label, steps=common + [step(label, (pattern,), child)])
                              for label, pattern in (("常规候诊", "普通候诊"), ("独立候诊", "独立候诊"))]
            route["accessibility_targets"] = step("核对可达性", ("母婴室", "儿童卫生间"), child)
        elif all(s in text for s in ("救护入口", "抢救", "CT", "手术部或重症监护")):
            route["paths"] = [dict(name="夜间推床转运", steps=[
                entrance("救护进场", "急诊"), step("救护交接", ("救护交接",), er),
                step("抢救", ("抢救室",), er), step("CT 检查", (r"CT\s*检查室",)),
                dict(activity="垂直转运", target_floor="三层" if "三层" in text else None,
                     alternative_departments=["手术部", "重症监护"])])]
        elif all(s in text for s in ("北侧后勤院", "清洁物资", "药房或诊区", "回收", "交接点")):
            route["paths"] = [
                dict(name="清洁物资补给", steps=[entrance("后勤进场", "后勤"),
                     step("清洁物资收发", ("清洁物资",)), dict(activity="送达", alternative_destinations=["药房", "诊区"])]),
                dict(name="使用后物品回收", steps=[dict(activity="由诊区回收"), step("回收交接", ("使用后物品回收",)),
                     dict(activity="北侧后勤院交接点")])]
        else:
            route["paths"] = []
        route["binding_status"] = "candidate_stages" if route["paths"] else "requires_interpretation"

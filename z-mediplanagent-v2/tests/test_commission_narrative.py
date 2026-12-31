"""Background and spatial review obligations in a structured commission."""
import unittest

from services.documents.commission_tables import table_functions
from services.documents.requirements import clauses
from services.documents.spatial_program import derive, planning_context
from test_commission_tables import SCALE, USES, contract


class NarrativeIntake(unittest.TestCase):
    def test_demographics_scope_and_survey_notes_do_not_conflict_with_loads(self):
        notes = [
            "委托建筑设计单位完成门诊建筑方案设计",
            "当地是沿海的地级市，地势平坦",
            "据当地统计部门年度公报，常住人口约 35 万人",
            "短时观察位另计", "面积如有调整，请注明理由",
            "门诊部占基本用房的 10%～12%，暂取 11%", "总建筑面积另含地下车库",
            "以场地西南角 A 为坐标原点，向北为 Y 轴正向，单位为米",
            "用地边界依次经过 A（0，0）、B（8，0）、C（2，8）并闭合",
            "图示说明 场地参照《当地水域规划》设定", "退距从道路红线量取",
            "道路宽度与退距均为暂定条件", "可使用附图 S-12 配套的 CAD 底图",
        ]
        source = "\n".join([SCALE, USES, *notes])
        facts = contract(source)
        self.assertEqual([clauses(source)[i] for i in facts["unresolved"]], [])
        self.assertEqual(facts["hard"], contract(SCALE, USES)["hard"])
        self.assertNotIn("conflicts", facts)
        self.assertEqual(planning_context(facts)["demand"], planning_context(contract(SCALE, USES))["demand"])

    def test_site_and_queue_conditions_are_retained_for_downstream_review(self):
        site = "方位\t用地相邻条件\t暂定退距\t与建筑的关系\n北侧\t绿地\t8 m\t北侧不设车行出入口"
        uses = USES.replace("排队不得占用主通道", "分流至诊室，另设轮椅停放处。沿途设置休息与轮椅停留位置。"
                            "治疗区留出转移和陪护空间")
        notes = ["实线为用地边界，箭头为建议接驳位置", "不同诊区分别组织候诊，可共用部分服务设施",
                 "其他楼层患者从入口前往楼梯时，应能避开等候队列", "上午复诊集中，下午转诊患者增多",
                 "若 10 名儿童各由一名家长陪同，20 人同时候诊至少需 40 m²"]
        source = "\n".join([site, uses, *notes])
        facts = contract(source)
        self.assertEqual([clauses(source)[i] for i in facts["unresolved"]], [])
        self.assertIn("轮椅停放处", [r["name"] for r in table_functions(facts)])
        program = derive(facts, {"departments": []}, [])
        indices = set(program["circulation"]["review_sources"])
        self.assertTrue(set(range(1, len(clauses(source)))) - {2} <= indices)
        self.assertFalse(program["floor"]["count_targets"])

    def test_no_background_category_swallows_new_mandates(self):
        for tail in ("，另设观察室", "，不得取消儿科", "，内科开诊6小时", "，至少两间治疗室",
                     "，每日80人次", "，必须增设药房", "，取消留观区", "，内科每人次15分钟"):
            for prefix in ("当地是沿海的地级市", "退距从道路红线量取", "上午复诊集中"):
                with self.subTest(tail=tail, prefix=prefix):
                    self.assertTrue(contract(USES, prefix + tail)["unresolved"])

    def test_scope_delivery_and_equipment_lists_are_not_indoor_functions(self):
        notes = ["地块、服务人口和业务量均为模拟委托条件",
                 "项目地块、建设规模和接诊量均为本次模拟委托的设定值",
                 "提交 PDF 及可编辑图纸、表格",
                 "首层重点满足复诊、换药和就诊需求",
                 "标明门诊与前场、落客区及相邻建筑的联系",
                 "标注轮廓、柱网、主要尺寸和门窗",
                 "按使用需求安排器材柜、治疗车和收集容器"]
        source = contract(USES, *notes)
        self.assertEqual(source["hard"], contract(USES)["hard"])
        self.assertEqual(source["unresolved"], [])
        indices = {clauses("\n".join([USES, *notes]))[i] for i in source["spatial"]["circulation_review"]}
        self.assertTrue(set(notes[2:]) <= indices)

    def test_list_review_retains_separate_obligations_and_room_lists(self):
        for note in ("提交PDF及图纸、另设咨询室", "标注轮廓、门窗、至少两间诊室",
                     "首层重点满足换药、不得取消诊室需求", "标明入口、通道，必须设置药房"):
            with self.subTest(note=note):
                self.assertTrue(contract(USES, note)["unresolved"])
        self.assertIn("器材库", [v["name"] for v in contract(USES, "器材库、治疗室")["hard"]])

"""The same explicit outpatient brief must survive its scale description."""
import unittest

from services.documents.requirements import bind


class OutpatientScope(unittest.TestCase):
    def test_whole_commission_keeps_all_stated_functions_and_source_indices(self):
        names = ["接诊", "等候", "挂号收费", "取药", "治疗", "换药", "超声检查", "心电检查"]
        for subject in ("门诊", "小型综合门诊", "中型门诊部", "大型综合医院门诊"):
            with self.subTest(subject=subject):
                reviewed = bind({"commission": subject + "应提供" + "、".join(names) + "。"}, 1)
                self.assertEqual(reviewed["unresolved"], [])
                self.assertEqual(reviewed["hard"], [dict(kind="function", name=n, source=0) for n in names])

    def test_a_department_or_an_exclusion_is_not_a_disposable_project_heading(self):
        for subject in ("儿科门诊", "不含门诊", "院区外的另一家医院门诊"):
            with self.subTest(subject=subject):
                reviewed = bind({"commission": subject + "应提供接诊、等候。"}, 1)
                self.assertEqual(reviewed["unresolved"], [0])
                self.assertEqual(reviewed["hard"], [])

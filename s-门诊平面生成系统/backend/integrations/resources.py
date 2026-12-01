"""Repository resources shared by the CLI and model adapter."""

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
VOCABULARY = ROOT / "p-平面标注与数据处理/训练数据/单层医院_v1/vocabulary.json"
RELATION_WEIGHTS = ROOT / "e-实验评估/20261114_Windows显卡训练/batch_20261114_103153_574675/seed_7/weights.pt"
LAYOUT_WEIGHTS = ROOT / "e-实验评估/20261116_边界条件布局训练/run_20261116_134811_740695/fold_0_seed_7/weights.pt"


def read_vocabulary():
    return json.loads(VOCABULARY.read_text(encoding="utf-8"))

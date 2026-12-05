"""Repository resources shared by the CLI and model adapter."""

import json
import os
from pathlib import Path


ROOT = Path(os.environ["MEDIPLAN_RESOURCE_ROOT"]).resolve() if os.environ.get("MEDIPLAN_RESOURCE_ROOT") else Path(__file__).resolve().parents[3]
VOCABULARY = ROOT / "p-平面标注与数据处理/训练数据/单层医院_v1/vocabulary.json"
RELATION_WEIGHTS = ROOT / "e-实验评估/20261114_Windows显卡训练/batch_20261114_103153_574675/seed_7/weights.pt"
LAYOUT_WEIGHTS = ROOT / "e-实验评估/20261116_边界条件布局训练/run_20261116_134811_740695/fold_0_seed_7/weights.pt"


def local_settings(root, *names):
    values = {}
    path = root / ".env"
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            name, separator, value = line.partition("=")
            if separator:
                values[name.strip()] = value.strip().strip('"').strip("'")
    return [os.environ.get(name) or values.get(name, "") for name in names]


def read_vocabulary():
    return json.loads(VOCABULARY.read_text(encoding="utf-8"))

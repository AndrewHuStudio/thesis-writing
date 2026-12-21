import json
from pathlib import Path


def project():
    return json.loads((Path(__file__).resolve().parents[1] / "experiments/phase110/B.json").read_bytes())


def sample():
    """Offline pressure test only. Online agents never receive this arrangement."""
    rooms = list(project()["rooms"])

    def hub(k, *ids):
        return dict(name=k, rooms=[rooms[i - 1] for i in ids])

    hubs = [
        [hub("收费厅", 27, 28, 29, 48, 49, 50)],
        [hub("取药区", 30, 31, 32, 33, 47, 43)],
        [hub("R001", 2, 3, 4, 5, 6, 7, 8, 9), hub("支持", 10, 11, 12, 13, 14)],
        [hub("R015", 16, 17, 18, 19, 20, 21), hub("辅助", 22, 23, 24, 25, 26)],
        [hub("采样厅", 36, 37, 38, 39, 40, 41, 42)],
        [hub("便民厅", 34, 35, 44, 45, 46, 51, 52)],
    ]
    return dict(
        groups=[dict(name=str(i), hubs=h) for i, h in enumerate(hubs)],
        direct=[["R031", "R032"], ["R032", "R033"], ["H040", "H041"]],
        main="B1",
        staff="B3",
        waste="B3",
        entries={"儿科": "B2"},
        first="0",
        near=[["0", "1"]],
    )

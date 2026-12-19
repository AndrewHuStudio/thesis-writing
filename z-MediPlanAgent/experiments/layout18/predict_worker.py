"""Run only in the model environment, with the frozen project's root as cwd."""

import json
import sys
from pathlib import Path


def main():
    sys.path.insert(0, str(Path.cwd()))
    from training.predict_access import predict

    jobs = json.load(sys.stdin)
    results = []
    for job in jobs:
        data = job["topology"]
        request = {"taxonomy_version": data["taxonomy_version"], "spaces": data["instances"]}
        result = predict(Path(job["run"]), request, model_name=job["model"], budget=job["limit"])
        results.append(result)
    json.dump(results, sys.stdout, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()

import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


cli, launch_pack = sys.argv[1:]
first, *others = json.loads(Path(launch_pack).read_text(encoding="utf-8"))
ambiguous = first["solution"].translate(str.maketrans("12", "00"))
other_tier = next(puzzle for puzzle in others if puzzle["difficulty"] != first["difficulty"])
mislabeled = [first | {"difficulty": other_tier["difficulty"]},
             *(puzzle if puzzle is not other_tier else puzzle | {"difficulty": first["difficulty"]}
               for puzzle in others)]

with TemporaryDirectory() as work:
    for records, message in (
        ([first | {"givens": "0"}, *others], "invalid grid"),
        ([first | {"givens": ambiguous}, *others], "multiple solutions"),
        ([first, *others, first], "duplicate givens"),
        (mislabeled, "got HoDoKu HARD"),
        ([first | {"score": first["score"] + 1}, *others], "score changed"),
    ):
        path = Path(work) / "pack.json"
        path.write_text(json.dumps(records), encoding="utf-8")
        result = subprocess.run([cli, "verify", path], capture_output=True, text=True, timeout=10)
        if result.returncode != 1 or message not in result.stderr:
            raise SystemExit(f"expected {message!r} and exit 1; got {result.returncode}: {result.stderr}")

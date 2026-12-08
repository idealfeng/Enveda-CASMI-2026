"""Save a read-only snapshot of the team's Kaggle competition submissions."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from kaggle_first_submission import make_api


COMPETITION = "enveda-CASMI26-molecule-id-mass-spectra"
FIELDS = ("ref", "date", "description", "status", "public_score", "error_description")


def main():
    rows = make_api().competition_submissions(COMPETITION, page_size=100)
    snapshot = dict(own=[{key: getattr(row, key, None) for key in FIELDS} for row in rows],
                    checked_at_utc=datetime.now(timezone.utc).isoformat(), read_only=True)
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "inventory.json"
    with path.open("x", encoding="utf-8") as file:
        json.dump(snapshot, file, ensure_ascii=False, indent=2, default=str)
    print(len(rows), 'official submissions read')


if __name__ == "__main__":
    main()

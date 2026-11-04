"""`python3 -m flow ...` is an alias of `python3 scripts/daily_pipeline.py ...` (run from scripts/)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from daily_pipeline import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())

"""Local built-in heuristics, also embedded in the browser by build_web.py.

Do not load rule expressions from the repository being inspected. Rules are
bounded, ASCII-oriented hints and may still omit safe files or miss secrets.
"""

import json
import re
from pathlib import Path

RULES = json.loads(Path(__file__).with_name("retention.json").read_bytes())
OVERLAP = RULES["overlap"]
SIGNALS = re.compile("|".join(RULES["content"]).encode("ascii"), re.IGNORECASE)
PATHS = re.compile(RULES["path"] + "|" + RULES["reserve"], re.IGNORECASE | re.ASCII)


def sensitive_name(path: str) -> bool:
    return PATHS.search(path) is not None

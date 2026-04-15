import os
import sys

from hypothesis import settings

BACKEND_ROOT = os.path.dirname(__file__)

if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

settings.register_profile("codex_no_example_db", settings(database=None))
settings.load_profile("codex_no_example_db")

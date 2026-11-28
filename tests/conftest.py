import os
import sys
import tempfile
from pathlib import Path

# Isolate all launcher user data (settings, database, caches) for the test run.
os.environ["JPHON_LAUNCHER_HOME"] = tempfile.mkdtemp(prefix="jphon-launcher-tests-")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.environ.setdefault("BDO_DATA_DIR", tempfile.mkdtemp(prefix="bdo_test_"))

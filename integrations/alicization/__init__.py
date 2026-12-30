import sys
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2] / "vendor/Alicization/src"
if not (SOURCE / "alicization/brain/tws").is_dir():
    raise ImportError("Run git submodule update --init vendor/Alicization")
if str(SOURCE) not in sys.path:
    sys.path.insert(0, str(SOURCE))

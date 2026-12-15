"""Double-click to open the Jarvis dashboard. No window stays open, and it stops itself after 3 idle hours."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))
import dashboard  # noqa: E402

dashboard.open_in_browser()

import sys
from pathlib import Path

# protocol.py has no Home Assistant imports; load it without the package
# __init__ (which does).
sys.path.insert(0, str(Path(__file__).parent.parent / "custom_components" / "ideal_led"))

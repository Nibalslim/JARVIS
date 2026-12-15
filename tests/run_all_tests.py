"""Run rebuild regressions from an installed overlay or standalone copy."""
from pathlib import Path
import sys
import unittest

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
if __name__ == "__main__":
    tests = unittest.defaultTestLoader.discover(str(root / "tests"), pattern="test_rebuild_*.py")
    sys.exit(not unittest.TextTestRunner(verbosity=2).run(tests).wasSuccessful())

"""Run all of Levain's tests, and fail if any were skipped: the browser tests skip themselves without Chromium.

    python3 deploy/railway/run_tests.py
"""
import os
import sys
import unittest
from pathlib import Path

root = Path(__file__).resolve().parents[2]
os.chdir(root)
sys.path.insert(0, str(root))
result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover("tests", top_level_dir="."))
if result.skipped:
    print(f"{len(result.skipped)} tests were skipped, so this run does not count.")
sys.exit(not result.wasSuccessful() or bool(result.skipped) or not result.testsRun)

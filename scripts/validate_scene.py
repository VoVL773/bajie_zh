"""Command-line entry point for scripts.simulation.validate_scene."""
from pathlib import Path
import runpy
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    runpy.run_module('scripts.simulation.validate_scene', run_name='__main__')

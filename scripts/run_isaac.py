"""Command-line entry point for scripts.simulation.run_isaac."""
from pathlib import Path
import runpy
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    runpy.run_module('scripts.simulation.run_isaac', run_name='__main__')

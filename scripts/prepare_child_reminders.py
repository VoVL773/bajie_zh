"""Command-line entry point for scripts.voice.prepare_child_reminders."""
from pathlib import Path
import runpy
import sys

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    runpy.run_module('scripts.voice.prepare_child_reminders', run_name='__main__')

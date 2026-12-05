"""Prepare four short local reminders; simulation never waits on online TTS."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import shutil
import subprocess
from scripts.simulation.child_attention import REMINDERS
from scripts.voice.lesson_voice import synthesize, AUDIO

from scripts.paths import ROOT
DEST = ROOT/'assets/attention-audio'


def prepare(item):
    issue, text = item
    DEST.mkdir(parents=True, exist_ok=True)
    try:
        voice = synthesize('attention', {'id': issue, 'speech': text})
        source = AUDIO/Path(voice['url']).name
        target = DEST/(issue+source.suffix)
        shutil.copy2(source, target)
        return {'issue': issue, 'file': target.name, 'source': 'edge_cached'}
    except Exception as error:
        if not shutil.which('espeak-ng'):
            raise RuntimeError(f'{issue}: Edge 不可用且未安装 espeak-ng，无法准备提醒音频') from error
        target = DEST/(issue+'.wav')
        subprocess.run(['espeak-ng', '-v', 'cmn', '-s', '145', '-w', str(target), text], check=True, timeout=20)
        return {'issue': issue, 'file': target.name, 'source': 'espeak-ng'}


if __name__ == '__main__':
    with ThreadPoolExecutor(max_workers=4) as pool:
        result = list(pool.map(prepare, REMINDERS.items()))
    print(json.dumps(result, ensure_ascii=False, indent=2))

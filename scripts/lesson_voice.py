"""Cached Mandarin narration and replaceable, explicit pinyin demonstration."""
import asyncio
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
AUDIO=ROOT/'reports/lesson-audio'
AUDIO.mkdir(parents=True,exist_ok=True)
RECORDINGS=ROOT/'config/lesson-recordings.json'

def recording_for(char,step):
    records=json.loads(RECORDINGS.read_text()) if RECORDINGS.exists() else {}
    name=records.get(f'{char}:{step}')
    return name if name and (AUDIO/name).is_file() else None

def synthesize(char,step):
    recording=recording_for(char,step['id'])
    if recording:return {'url':'/lesson-audio/'+recording,'source':'uploaded','note':'本句使用上传的录音'}
    syllable_note='自然人声读完整音节；拆音拼读可上传标准录音' if step['id']=='pinyin' else '普通话合成语音'
    key=hashlib.sha256((step['speech']+'neural-v2').encode()).hexdigest()[:24]
    name=key+'.mp3'; dest=AUDIO/name
    if dest.exists():return {'url':'/lesson-audio/'+name,'source':'neural','note':syllable_note}
    async def generate():
        import edge_tts
        await asyncio.wait_for(edge_tts.Communicate(step['speech'],'zh-CN-XiaoxiaoNeural',rate='-15%').save(str(dest)),timeout=12)
    try:
        asyncio.run(generate())
        if dest.stat().st_size<100:raise ValueError('Empty speech')
        return {'url':'/lesson-audio/'+name,'source':'neural','note':syllable_note}
    except Exception as error:
        dest.unlink(missing_ok=True)
        raise RuntimeError('自然人声暂不可用，请稍后重听，或上传本句录音') from error

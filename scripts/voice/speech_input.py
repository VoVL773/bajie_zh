"""Local Mandarin transcription; audio stays in memory and is never persisted."""
import base64
import binascii
import io
import os
import threading
import time
from functools import lru_cache

MAX_BYTES = 3_000_000
MAX_SECONDS = 30
MODEL_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def recognizer():
    try:
        from faster_whisper import WhisperModel
    except ImportError as error:
        raise RuntimeError('语音识别依赖未安装，请安装 requirements-voice.txt') from error
    model = os.environ.get('BAJIE_ASR_MODEL', 'base')
    return WhisperModel(model, device='cpu', compute_type='int8', cpu_threads=4)


def transcribe_audio(encoded):
    if not isinstance(encoded, str) or len(encoded) > 4_000_100:
        raise ValueError('请使用 3 MB 以内、30 秒以内的录音')
    try:
        raw = base64.b64decode(encoded.split(',', 1)[-1], validate=True)
    except (ValueError, binascii.Error) as error:
        raise ValueError('录音编码无效，请重新录音') from error
    if not 100 <= len(raw) <= MAX_BYTES:
        raise ValueError('请使用 3 MB 以内、30 秒以内的录音')
    from faster_whisper.audio import decode_audio
    try:
        samples = decode_audio(io.BytesIO(raw), sampling_rate=16000)
    except Exception as error:
        raise ValueError('无法读取录音，请使用 WAV、MP3、M4A、OGG 或 WebM 音频') from error
    duration = len(samples) / 16000
    if duration > MAX_SECONDS + 0.5:
        raise ValueError('录音超过 30 秒，请分成短句测试')
    if duration < 0.2:
        raise ValueError('录音太短，请说完一句话再停止')
    if not MODEL_LOCK.acquire(blocking=False):
        raise RuntimeError('正在识别另一段录音，请稍后重试')
    started = time.monotonic()
    try:
        model = recognizer()
        segments, _ = model.transcribe(samples, language='zh', beam_size=5,
            vad_filter=True, condition_on_previous_text=False)
        text = ''.join(segment.text for segment in segments).strip()
        from opencc import OpenCC
        text = OpenCC('t2s').convert(text)
    except Exception as error:
        raise RuntimeError('本地语音识别未完成，请检查模型是否已下载后重试：' + str(error)) from error
    finally:
        MODEL_LOCK.release()
    return {'text': text, 'language': 'zh', 'model': 'Whisper ' + os.environ.get('BAJIE_ASR_MODEL', 'base'),
            'duration': round(duration, 2), 'elapsed': round(time.monotonic() - started, 2)}

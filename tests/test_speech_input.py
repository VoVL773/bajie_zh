"""Speech input validation and HTTP boundary, without downloading a model."""
import base64
import io
import json
import sys
import threading
import unittest
import urllib.request
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scripts.voice.speech_input as speech
import scripts.server.hanzi_server as server


def recording(seconds=1):
    stream=io.BytesIO()
    with wave.open(stream,'wb') as wav:
        wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000)
        wav.writeframes(b'\x00\x00'*int(16000*seconds))
    return base64.b64encode(stream.getvalue()).decode()


class SpeechTests(unittest.TestCase):
    def test_mandarin_is_simplified_and_never_uses_chat(self):
        model=SimpleNamespace(transcribe=lambda *a,**k: (iter([SimpleNamespace(text='我們來學漢字吧。')]),None))
        with patch.object(speech,'recognizer',return_value=model):result=speech.transcribe_audio(recording())
        self.assertEqual(result['text'],'我们来学汉字吧。')
        self.assertEqual(result['duration'],1);self.assertEqual(result['language'],'zh')

    def test_invalid_audio_and_long_recordings_are_rejected_before_model(self):
        with patch.object(speech,'recognizer',side_effect=AssertionError('model must not run')):
            for value in [None,'%%%','a'*4_000_101,base64.b64encode(b'bad audio'*20).decode(),recording(31),recording(.1)]:
                with self.subTest(value_type=type(value).__name__),self.assertRaises(ValueError):speech.transcribe_audio(value)

    def test_silence_cannot_invent_a_draft(self):
        model=SimpleNamespace(transcribe=lambda *a,**k: (iter([]),None))
        with patch.object(speech,'recognizer',return_value=model):
            self.assertEqual(speech.transcribe_audio(recording())['text'],'')

    def test_busy_model_returns_retry_instead_of_parallel_inference(self):
        speech.MODEL_LOCK.acquire()
        try:
            with self.assertRaisesRegex(RuntimeError,'另一段录音'):speech.transcribe_audio(recording())
        finally:speech.MODEL_LOCK.release()

    def test_model_error_releases_lock(self):
        with patch.object(speech,'recognizer',side_effect=RuntimeError('unavailable')):
            with self.assertRaisesRegex(RuntimeError,'模型'):speech.transcribe_audio(recording())
        self.assertFalse(speech.MODEL_LOCK.locked())

    def test_http_transcription_has_no_dialogue_or_board_side_effect(self):
        http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
        try:
            req=urllib.request.Request(f'http://127.0.0.1:{http.server_port}/api/transcribe',data=json.dumps({'audio':'sample'}).encode(),headers={'Content-Type':'application/json'})
            with patch.object(server,'transcribe_audio',return_value={'text':'我们来学汉字吧'}) as recognizer,patch.object(server,'dialogue',side_effect=AssertionError('must wait for send')),patch.object(server,'publish_card',side_effect=AssertionError('must wait for send')):
                with urllib.request.urlopen(req) as response:result=json.load(response)
            self.assertEqual(result['text'],'我们来学汉字吧');recognizer.assert_called_once_with('sample')
        finally:http.shutdown();http.server_close();thread.join()


if __name__=='__main__':unittest.main()

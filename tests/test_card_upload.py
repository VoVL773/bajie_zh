"""HTTP card creation, uploaded GIF replay metadata, and automatic tone marks."""
import base64
import io
import json
import sys
import tempfile
import threading
import unittest
import urllib.request
import urllib.error
from pathlib import Path
from unittest.mock import patch
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scripts.server.hanzi_server as server
import scripts.vision.hanzi_strokes as strokes

class CardUploadTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();root=Path(self.temp.name)
        self.patches=[patch.object(server,'CUSTOM',root/'cards.json'),patch.object(server,'CARDS',[]),
                      patch.object(server,'BY_CHAR',{}),patch.object(strokes,'ROOT',root),
                      patch.object(strokes,'CACHE',root/'cache'),patch.object(server,'STROKE_CACHE',root/'cache'),
                      patch.object(strokes,'TEXTURES',root/'textures')]
        for p in self.patches:p.start()
        self.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.url=f'http://127.0.0.1:{self.http.server_port}'
    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def request(self,path,data=None):
        request=urllib.request.Request(self.url+path,data=json.dumps(data).encode() if data is not None else None,headers={'Content-Type':'application/json'})
        try:
            with urllib.request.urlopen(request) as response:return response.status,json.load(response)
        except urllib.error.HTTPError as error:return error.code,json.load(error)
    def card(self):
        raw=io.BytesIO();Image.new('RGB',(32,32),'white').save(raw,format='GIF',save_all=True,append_images=[Image.new('RGB',(32,32),'black')],duration=[80,160],loop=0)
        return dict(char='林',pinyin='',strokes=8,words='树林、森林',meaning='很多树在一起。',question='你在哪里见过树林？',answer='公园里有树林。',gif=base64.b64encode(raw.getvalue()).decode())
    def test_upload_persist_and_serve_one_shot(self):
        code,card=self.request('/api/cards',self.card());self.assertEqual(code,200);self.assertEqual(card['pinyin'],'lín')
        code,meta=self.request('/api/strokes?char=%E6%9E%97');self.assertEqual(code,200);self.assertEqual(meta['count'],8)
        self.assertTrue(meta['uploaded']);self.assertEqual(meta['durations_ms'],[80,160])
        self.assertTrue(all(Path(name).parts[0]=='林' for name in meta['frames']))
        self.assertTrue(all((strokes.TEXTURES/name).is_file() for name in meta['frames']))
        self.assertFalse(list(strokes.TEXTURES.glob('stroke-*.png')))
        with urllib.request.urlopen(self.url+meta['url']) as response:
            with Image.open(io.BytesIO(response.read())) as gif:
                self.assertEqual(gif.n_frames,2);self.assertNotIn('loop',gif.info)
        self.assertTrue((strokes.ROOT/'assets/hanzi-gifs/林.gif').is_file())
        saved=json.loads(server.CUSTOM.read_text())[0];self.assertEqual(saved['gif_key'],card['gif_key'])
        data=self.card();data.pop('gif');data.update(update=True,meaning='两棵树。')
        code,updated=self.request('/api/cards',data);self.assertEqual(code,200);self.assertEqual(updated['gif_key'],card['gif_key'])
    def test_new_card_requires_gif_and_open_reference(self):
        data=self.card();data.pop('gif');self.assertEqual(self.request('/api/cards',data)[0],400)
        data=self.card();data['answer']='';self.assertEqual(self.request('/api/cards',data)[0],400)
    def test_static_or_fake_gif_rejected(self):
        data=self.card();raw=io.BytesIO();Image.new('RGB',(32,32)).save(raw,format='PNG');data['gif']=base64.b64encode(raw.getvalue()).decode()
        self.assertEqual(self.request('/api/cards',data)[0],400);self.assertFalse(server.CUSTOM.exists())
    def test_pinyin_tones_and_multiple_readings(self):
        self.assertEqual(server.readings('水')[0],'shuǐ');self.assertEqual(server.readings('山')[0],'shān')
        readings=server.readings('行');self.assertIn('xíng',readings);self.assertIn('háng',readings)
        self.assertEqual(self.request('/api/pinyin?char=%E6%B0%B4')[1]['readings'][0],'shuǐ')

if __name__=='__main__':unittest.main()

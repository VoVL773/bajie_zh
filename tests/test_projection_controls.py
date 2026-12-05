"""Natural scene commands publish the same image to projection and simulator."""
import json
import io
import base64
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch
from PIL import Image
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import scripts.server.hanzi_server as server
from scripts.lesson.tutor_controls import scene_command, offer_confirmation, handwriting_lesson_request
from scripts.lesson.tutor_dialogue import dialogue

class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
        for d in ['reports','assets/textures']:(self.root/d).mkdir(parents=True)
        shutil.copytree(server.ROOT/'web',self.root/'web')
        self.cards=list(server.CARDS)
        self.patches=[patch.object(server,'ROOT',self.root),patch.object(server,'CARDS',self.cards),
                      patch.object(server,'LESSON_OFFERS',{}),
                      patch.object(server,'BY_CHAR',{c['char']:c for c in self.cards})]
        for p in self.patches:p.start()
        self.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler)
        self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
        self.url=f'http://127.0.0.1:{self.http.server_port}'
    def tearDown(self):
        self.http.shutdown();self.http.server_close();self.thread.join()
        for p in reversed(self.patches):p.stop()
        self.temp.cleanup()
    def get(self,path):
        with urllib.request.urlopen(self.url+path) as response:return response.read()
    def say(self,text,**extra):
        data={'char':'水','answer':text,'sound':False,'board_kind':'card',**extra}
        request=urllib.request.Request(self.url+'/api/dialogue',data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(request) as response:return json.load(response)
    def test_say_character_switches_both_displays(self):
        r=self.say('八界，讲一下山');self.assertEqual(r['action'],'card');self.assertTrue(r['teach']);self.assertEqual(r['card']['char'],'山')
        state=json.loads(self.get('/api/projection'));self.assertEqual(state['char'],'山');self.assertEqual(state['texture'],r['board']['texture'])
        self.assertTrue(self.get('/board-assets/'+state['texture']).startswith(b'\x89PNG'))
        self.assertIn('八界 · 黑板投影',self.get('/projection').decode())
    def test_start_learning_without_selected_card_randomly_draws_available_character(self):
        with patch('scripts.lesson.tutor_controls.random.choice',return_value=self.cards[2]):
            result=self.say('我们来学汉字吧',char=None,board_kind='none')
        self.assertEqual(result['card']['char'],self.cards[2]['char'])
        self.assertTrue(result['teach']);self.assertIn('随机抽到了',result['text'])
        self.assertEqual(json.loads(self.get('/api/projection'))['char'],self.cards[2]['char'])

    def test_recognize_and_project_keeps_shared_handwriting(self):
        image,_=self.recognition_offer()
        before=self.get('/api/handwriting')
        def recognize(*args,**kwargs):
            return dialogue(*args,**kwargs,reader=lambda *_:('月','encoded',{}))
        with patch.object(server,'dialogue',side_effect=recognize):
            result=self.say('认认黑板上的字',char=None,board_kind='write',image=image,project_recognized=True)
        self.assertEqual(result['action'],'card');self.assertFalse(result['teach'])
        self.assertEqual(json.loads(self.get('/api/projection'))['char'],'月')
        self.assertEqual(self.get('/api/handwriting'),before)
        self.assertIn('详细信息',result['text']);self.assertNotIn('offer',result)

    def test_declining_random_learning_does_not_select_a_card(self):
        for text in ['我们先不学汉字吧','我不想学汉字','不要随机抽一个汉字']:
            self.assertIsNone(scene_command(text,self.cards),text)

    def test_handwriting_command_makes_real_blank_board(self):
        self.say('投影山');r=self.say('我要手写')
        self.assertEqual(r['action'],'write');state=json.loads(self.get('/api/projection'))
        self.assertEqual(state['kind'],'handwriting');self.assertNotIn('animation',state)
        im=Image.open(self.root/'assets/textures'/state['texture']);self.assertEqual(im.getextrema(),((29,29),(47,47),(46,46)))

    def test_standalone_handwriting_publishes_ink_and_invalidates_old_lesson(self):
        self.assertIn('家长手写黑板',self.get('/handwriting').decode())
        self.assertIn('canvas.onpointerdown',self.get('/handwriting.js?v=test').decode())
        self.assertIn('汉字小课堂',self.get('/?teach=%E6%9C%A8').decode())
        def post(path,data):
            request=urllib.request.Request(self.url+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(request) as response:return json.load(response)
        session=post('/api/lesson',{'char':'水'})['session']
        image=Image.new('RGB',(1650,1000),'#1d2f2e')
        image.putpixel((800,500),(246,241,218))
        raw=io.BytesIO();image.save(raw,format='PNG')
        paths=[{'width':12,'points':[[800,500]]}]
        state=post('/api/write',{'image':'data:image/png;base64,'+base64.b64encode(raw.getvalue()).decode(),'paths':paths,'source':'control-page'})
        self.assertEqual(state['kind'],'handwriting')
        projection=json.loads(self.get('/api/projection'))
        self.assertEqual(projection['texture'],state['texture'])
        shared=json.loads(self.get('/api/handwriting'))
        self.assertEqual(shared['paths'],paths)
        self.assertEqual(shared['source'],'control-page')
        self.assertEqual(shared['version'],state['version'])
        cleared=post('/api/write',{'image':'data:image/png;base64,'+base64.b64encode(raw.getvalue()).decode(),'paths':[],'source':'screen-page'})
        self.assertGreater(cleared['version'],state['version'])
        self.assertEqual(json.loads(self.get('/api/handwriting'))['paths'],[])
        published=Image.open(io.BytesIO(self.get('/board-assets/'+state['texture'])))
        self.assertEqual(published.getpixel((800,500)),(246,241,218))
        self.assertIsNone(server.LESSON_SESSION)
        self.assertTrue(json.loads((self.root/'reports/lesson-command.json').read_text())['stop'])
        request=urllib.request.Request(self.url+'/api/dialogue',data=json.dumps({'char':'水','step':'question-0','session':session,'answer':'4','sound':False}).encode(),headers={'Content-Type':'application/json'})
        with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(request)
        self.assertEqual(error.exception.code,400)

    def test_wrong_stroke_answer_automatically_restarts_animation_on_both_displays(self):
        def post(path,data):
            req=urllib.request.Request(self.url+path,data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
            with urllib.request.urlopen(req) as response:return json.load(response)
        session=post('/api/lesson',{'char':'水'})['session']
        data={'char':'水','step':'question-0','session':session,'answer':'3','sound':False,'board_kind':'card'}
        wrong=server.assess(server.BY_CHAR['水'],next(s for s in server.steps_for(server.BY_CHAR['水']) if s['id']=='question-0'),'3')
        with patch.object(server,'dialogue',side_effect=lambda *a,**k:dict(wrong,dialogue=False)),patch.object(server,'synthesize',return_value={}):
            first=post('/api/dialogue',data)
            again=post('/api/dialogue',data)
            legacy=post('/api/lesson/reply',data)
        self.assertFalse(first['advance']);self.assertNotIn('点一下',first['text'])
        self.assertTrue(first['board']['animation']['playing'])
        self.assertGreater(again['board']['animation']['started'],first['board']['animation']['started'])
        self.assertTrue(legacy['board']['animation']['playing'])
        projection=json.loads(self.get('/api/projection'))
        self.assertEqual(projection['animation'],legacy['board']['animation'])
    def test_ordinary_answer_and_negation_are_not_scene_commands(self):
        for text in ['水有7画','我在黑板上写好字了','喝水是什么意思','不要切换到手写','我不想学山']:
            self.assertIsNone(scene_command(text,self.cards),text)
        self.assertIsNone(scene_command('讲一下森',self.cards))
    def recognition_offer(self):
        self.say('我要手写')
        raw=io.BytesIO();Image.new('RGB',(1650,1000),'#1d2f2e').save(raw,format='PNG')
        image='data:image/png;base64,'+base64.b64encode(raw.getvalue()).decode()
        result={'text':'这个看起来是“水”，需要我讲解一下吗？','recognized':'水','dialogue':True,'advance':False}
        with patch.object(server,'dialogue',return_value=result):
            offer=self.say('写好了',char='山',board_kind='write',image=image)
        self.assertNotIn('action',offer)
        self.assertEqual(json.loads(self.get('/api/projection'))['kind'],'handwriting')
        return image,offer['offer']
    def test_recognized_character_waits_for_confirmation_then_projects(self):
        image,token=self.recognition_offer()
        r=self.say('需要',char='山',board_kind='write',image=image,offer=token)
        self.assertEqual(r['action'],'card');self.assertEqual(r['card']['char'],'水');self.assertTrue(r['teach'])
        self.assertEqual(json.loads(self.get('/api/projection'))['char'],'水')
        self.assertNotIn(token,server.LESSON_OFFERS)
    def test_decline_keeps_handwriting(self):
        image,token=self.recognition_offer()
        r=self.say('不用',board_kind='write',image=image,offer=token)
        self.assertTrue(r['clear_offer']);self.assertNotIn('action',r)
        self.assertEqual(json.loads(self.get('/api/projection'))['kind'],'handwriting')
    def test_explicit_teach_request_recognizes_then_projects_written_character(self):
        image,token=self.recognition_offer()
        def recognize(*args,**kwargs):
            return dialogue(*args,**kwargs,reader=lambda *_:('月','encoded',{}))
        with patch.object(server,'dialogue',side_effect=recognize):
            r=self.say('讲解我写的这个字',char='下',board_kind='write',image=image,offer=token)
        self.assertEqual(r['action'],'card');self.assertTrue(r['teach'])
        self.assertEqual(r['card']['char'],'月');self.assertNotIn('offer',r)
        self.assertNotIn(token,server.LESSON_OFFERS)
        self.assertEqual(json.loads(self.get('/api/projection'))['char'],'月')
    def test_unknown_written_character_cannot_start_other_card(self):
        image,_=self.recognition_offer()
        def recognize(*args,**kwargs):
            return dialogue(*args,**kwargs,reader=lambda *_:('森','encoded',{}))
        with patch.object(server,'dialogue',side_effect=recognize):
            r=self.say('讲解我写的这个字',board_kind='write',image=image)
        self.assertNotIn('action',r);self.assertIn('没有它的讲解卡片',r['text'])
        self.assertEqual(json.loads(self.get('/api/projection'))['kind'],'handwriting')
    def test_negated_teaching_does_not_trigger_written_lesson(self):
        for text in ['不要讲解我写的这个字','先不讲一下这个字','水是什么意思']:
            self.assertFalse(handwriting_lesson_request(text),text)
    def test_changed_image_cannot_accept_old_recognition(self):
        image,token=self.recognition_offer()
        r=self.say('好呀',board_kind='write',image=image+'changed',offer=token)
        self.assertTrue(r['clear_offer']);self.assertNotIn('action',r)
        self.assertEqual(json.loads(self.get('/api/projection'))['kind'],'handwriting')
    def test_confirmation_phrases(self):
        for text in ['需要','好呀','好的！','可以','讲吧']:self.assertTrue(offer_confirmation(text))
        for text in ['不需要','不用','先不讲','你认错了']:self.assertFalse(offer_confirmation(text))
        for text in ['为什么','水有4画','我在黑板上写好字了']:self.assertIsNone(offer_confirmation(text))
    def test_parent_board_after_lesson_has_no_practice_target(self):
        image,token=self.recognition_offer()
        start=self.say('我要手写',taught_char='水',practice_char='水')
        self.assertNotIn('practice_char',start)
        self.assertIn('家长',start['text']);self.assertNotIn('第一笔',start['text'])
        before=self.get('/api/projection')
        def recognize(*args,**kwargs):
            return dialogue(*args,**kwargs,reader=lambda *_:('月','encoded',{}))
        with patch.object(server,'dialogue',side_effect=recognize):
            r=self.say('家长写好了',board_kind='write',image=image,practice_char='水')
        self.assertEqual(r['recognized'],'月')
        self.assertIn('offer',r);self.assertNotIn('action',r)
        self.assertIn('需要我讲解',r['text'])
        self.assertEqual(self.get('/api/projection'),before)
    def test_free_writing_is_parent_board(self):
        r=self.say('我要自由手写',taught_char='水',practice_char='水')
        self.assertEqual(r['action'],'write')
        self.assertNotIn('practice_char',r);self.assertIn('家长',r['text'])
    def test_child_commands_require_live_simulator_and_are_scoped_to_run(self):
        self.assertFalse(json.loads(self.get('/api/child-state'))['available'])
        request=urllib.request.Request(self.url+'/api/child-command',data=b'{"action":"running"}',headers={'Content-Type':'application/json'})
        with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(request)
        self.assertEqual(error.exception.code,400)
        state={'updated':time.time(),'run_id':'new-run'}
        (self.root/'reports/child-sim-state.json').write_text(json.dumps(state))
        with urllib.request.urlopen(request) as response:r=json.load(response)
        command=json.loads((self.root/'reports/child-command.json').read_text())
        self.assertTrue(r['accepted']);self.assertEqual(command['run_id'],'new-run')
        self.assertEqual(command['action'],'running')
        state['updated']=time.time()-10
        (self.root/'reports/child-sim-state.json').write_text(json.dumps(state))
        self.assertFalse(json.loads(self.get('/api/child-state'))['available'])
    def test_child_reminder_does_not_call_online_tts(self):
        audio=self.root/'assets/attention-audio';audio.mkdir()
        (audio/'running.mp3').write_bytes(b'ID3-local-reminder')
        request=urllib.request.Request(self.url+'/api/child-reminder',data=b'{"issue":"running"}',headers={'Content-Type':'application/json'})
        with patch.object(server,'synthesize',side_effect=AssertionError('Must use prepared local reminder')):
            with urllib.request.urlopen(request) as response:r=json.load(response)
        self.assertEqual(self.get(r['audio']['url']),b'ID3-local-reminder')

if __name__=='__main__':unittest.main()

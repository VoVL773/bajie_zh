"""Context chat must not bypass grading or pretend a projected card is handwriting."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from tutor_dialogue import dialogue
from hanzi_server import BY_CHAR
from lesson_plan import steps_for

class DialogueTests(unittest.TestCase):
    def setUp(self):self.card=BY_CHAR['水']
    def decision(self,kind,text='我们一起想一想。'):
        return lambda *args:json.dumps({'kind':kind,'text':text},ensure_ascii=False)
    def test_idle_can_talk_without_lesson(self):
        r=dialogue(self.card,'水是什么？','none',chat=self.decision('chat','水是我们每天要喝的。'))
        self.assertIn('水',r['text']);self.assertTrue(r['dialogue']);self.assertFalse(r['advance'])
    def test_projected_card_is_not_handwriting(self):
        def forbidden(*args):raise AssertionError('Projected card must not be OCRed')
        r=dialogue(self.card,'我写好字了','card',image=object(),chat=self.decision('inspect'),reader=forbidden)
        self.assertIn('投影卡片',r['text']);self.assertFalse(r['advance'])
    def test_empty_board_does_not_claim_to_see_a_character(self):
        r=dialogue(self.card,'写好了','write',chat=self.decision('inspect'))
        self.assertIn('空',r['text']);self.assertNotIn('认出来',r['text'])
    def test_writing_is_read_before_feedback(self):
        seen=[]
        def reader(image):seen.append(image);return '木','encoded',{}
        image=object();r=dialogue(self.card,'帮我看看','write',image=image,chat=self.decision('inspect'),reader=reader)
        self.assertEqual(seen,[image]);self.assertEqual(r['recognized'],'木')
        self.assertEqual(r['text'],'这个看起来是“木”，需要我讲解一下吗？')
        self.assertNotIn('action',r);self.assertFalse(r['advance'])
    def test_ocr_failure_does_not_become_praise(self):
        def fail(*args):raise TimeoutError()
        r=dialogue(self.card,'写好了','write',image=object(),chat=self.decision('inspect'),reader=fail)
        self.assertTrue(r['recognition_unavailable']);self.assertFalse(r['advance'])
    def test_teach_written_character_reads_image_without_chat_guess(self):
        def forbidden(*args):raise AssertionError('Must read handwriting before chatting')
        for text in ['讲解我写的这个字','讲一下我写的字','教我这个字','讲讲黑板上的字']:
            image=object();seen=[]
            def reader(value):seen.append(value);return '月','encoded',{}
            r=dialogue(self.card,text,'write',image=image,chat=forbidden,reader=reader)
            self.assertEqual(seen,[image],text);self.assertEqual(r['recognized'],'月')
            self.assertTrue(r['teach_requested'],text)
    def test_teach_request_does_not_invent_missing_handwriting(self):
        r=dialogue(self.card,'讲解我写的这个字','write')
        self.assertIn('空',r['text']);self.assertNotIn('recognized',r)
    def test_practice_teach_request_still_keeps_practice(self):
        r=dialogue(self.card,'讲解我写的这个字','write',image=object(),practice=True,
                   reader=lambda *_:('月','encoded',{}))
        self.assertTrue(r['practice_review']);self.assertFalse(r['teach_requested'])
    def test_practice_finished_never_invites_restart(self):
        for recognized in ['水','木']:
            r=dialogue(self.card,'我写好了','write',image=object(),practice=True,reader=lambda *_:(recognized,'encoded',{}))
            self.assertTrue(r['practice_review']);self.assertFalse(r['advance'])
            self.assertNotIn('需要我讲解',r['text']);self.assertNotIn('action',r)
            self.assertNotIn('offer',r)
    def test_wrong_stroke_answer_uses_existing_grader(self):
        step=next(s for s in steps_for(self.card) if s.get('question_index')==0)
        r=dialogue(self.card,'水有7画','card',step=step,chat=self.decision('answer','答对了！'))
        self.assertFalse(r['correct']);self.assertFalse(r['advance']);self.assertIn('有4画，不是7画',r['text'])
    def test_side_question_keeps_current_question(self):
        step=next(s for s in steps_for(self.card) if s.get('question_index')==0)
        r=dialogue(self.card,'喝水是什么意思','card',step=step,chat=self.decision('chat','喝水就是把水喝进嘴里。'))
        self.assertTrue(r['dialogue']);self.assertFalse(r['advance']);self.assertIsNone(r['correct'])
    def test_natural_confirmation_can_advance_reading(self):
        step=steps_for(self.card)[1]
        r=dialogue(self.card,'我跟着念完啦','card',step=step,chat=self.decision('ready'))
        self.assertTrue(r['correct']);self.assertTrue(r['advance'])

if __name__=='__main__':unittest.main()

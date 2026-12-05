"""Context chat must not bypass grading or pretend a projected card is handwriting."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.lesson.tutor_dialogue import dialogue
from scripts.server.hanzi_server import BY_CHAR
from scripts.lesson.lesson_plan import steps_for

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
        for text in ['讲解我写的这个字','讲一下我写的字','教我这个字','讲讲黑板上的字','讲讲家长写的字','讲一下妈妈写的字']:
            image=object();seen=[]
            def reader(value):seen.append(value);return '月','encoded',{}
            r=dialogue(self.card,text,'write',image=image,chat=forbidden,reader=reader)
            self.assertEqual(seen,[image],text);self.assertEqual(r['recognized'],'月')
            self.assertTrue(r['teach_requested'],text)
    def test_teach_request_does_not_invent_missing_handwriting(self):
        r=dialogue(self.card,'讲解我写的这个字','write')
        self.assertIn('空',r['text']);self.assertNotIn('recognized',r)
    def test_parent_writing_is_recognized_without_selected_card_bias(self):
        for recognized in ['水','木']:
            r=dialogue(self.card,'家长写好了','write',image=object(),reader=lambda *_:(recognized,'encoded',{}))
            self.assertEqual(r['recognized'],recognized)
            self.assertIn('需要我讲解',r['text'])
            self.assertNotIn('practice_review',r)
            self.assertNotIn('练',r['text'])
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

    def test_exact_repetition_advances_without_model_routing(self):
        def forbidden(*args):raise AssertionError('Exact follow-along must not depend on model routing')
        card=BY_CHAR['月'];steps=steps_for(card)
        for step,answers in [(steps[0],['月','月。']), (steps[1],['月','yuè','yue']),
                             (steps[3],[card['words'][0]])]:
            for answer in answers:
                with self.subTest(step=step['id'],answer=answer):
                    r=dialogue(card,answer,'card',step=step,chat=forbidden)
                    self.assertTrue(r['correct']);self.assertTrue(r['advance']);self.assertFalse(r['dialogue'])

    def test_repetition_does_not_skip_question_or_wrong_word(self):
        card=BY_CHAR['月'];steps=steps_for(card)
        for step,answer in [(steps[-2],'月'),(steps[3],'月'),(steps[1],'月是什么意思？')]:
            r=dialogue(card,answer,'card',step=step,chat=self.decision('chat'))
            self.assertFalse(r['advance']);self.assertTrue(r['dialogue'])

    def test_word_choice_skips_the_word_already_answered(self):
        card=BY_CHAR['月'];steps=steps_for(card)
        for step,answer,target in [(steps[2],'月亮','word-1'),(steps[2],'我选月亮','word-1'),
                                   (steps[3],'月亮','word-1'),(steps[4],'月光','question-0')]:
            r=dialogue(card,answer,'card',step=step,chat=self.decision('chat'))
            self.assertTrue(r['advance']);self.assertEqual(r['next_step'],target)

    def test_natural_continue_expressions_are_not_model_dependent(self):
        for answer in ['认识','还有','接着讲']:
            r=dialogue(BY_CHAR['月'],answer,'card',step=steps_for(BY_CHAR['月'])[3],chat=self.decision('chat'))
            self.assertTrue(r['advance']);self.assertFalse(r['dialogue'])

    def test_life_followup_response_keeps_feedback_and_completed_word(self):
        card=BY_CHAR['月'];history=[{'role':'user','content':'月亮'},
            {'role':'assistant','content':'月亮可以用来组词。你知道晚上妈妈会看什么吗？'}]
        def chat(messages,schema):
            self.assertEqual(messages[-2],history[-1])
            self.assertIn('lesson_goal',messages[0]['content'])
            self.assertEqual(schema['properties']['kind']['enum'],['ready'])
            return json.dumps({'kind':'ready','text':'妈妈看手机呀，我们接着看看月光。','completed_word':'月亮'},ensure_ascii=False)
        r=dialogue(card,'会看手机','card',history,steps_for(card)[2],chat=chat)
        self.assertTrue(r['advance']);self.assertEqual(r['next_step'],'word-1');self.assertIn('手机',r['text'])

    def test_teacher_example_does_not_count_as_child_completion(self):
        card=BY_CHAR['月'];step=steps_for(card)[2]
        history=[{'role':'assistant','content':'可以组月亮，你认识吗？'}]
        def chat(messages,schema):
            self.assertIn('chat',schema['properties']['kind']['enum'])
            return self.decision('chat')()
        r=dialogue(card,'不认识','card',history,step,chat=chat)
        self.assertFalse(r['advance'])

    def test_new_help_request_keeps_completed_word_but_does_not_force_advance(self):
        card=BY_CHAR['月'];step=steps_for(card)[2]
        history=[{'role':'user','content':'月亮'}]
        def chat(messages,schema):
            self.assertIn('chat',schema['properties']['kind']['enum'])
            return self.decision('chat','月光就是月亮照来的光。')()
        r=dialogue(card,'月光是什么意思？','card',history,step,chat=chat)
        self.assertFalse(r['advance'])
        r=dialogue(card,'认识','card',history,step,chat=chat)
        self.assertEqual(r['next_step'],'word-1')

    def test_life_questions_can_still_be_asked(self):
        r=dialogue(self.card,'妈妈喜欢喝水','card',step=steps_for(self.card)[0],
            chat=self.decision('chat','妈妈平时喜欢用什么杯子喝水呢？'))
        self.assertIn('什么杯子',r['text']);self.assertFalse(r['advance'])

    def test_advancing_feedback_does_not_leave_a_new_unanswered_question(self):
        card=BY_CHAR['月']
        r=dialogue(card,'我跟着念完啦','card',step=steps_for(card)[1],
            chat=self.decision('ready','读得很好，我们继续好吗？'))
        self.assertTrue(r['advance']);self.assertNotIn('？',r['text'])

    def test_continue_cannot_skip_a_formal_question(self):
        r=dialogue(self.card,'还有','card',step=steps_for(self.card)[-2],chat=self.decision('answer'))
        self.assertFalse(r['advance']);self.assertFalse(r['correct'])

if __name__=='__main__':unittest.main()

"""Regression checks for grading, two-question plans and actual stroke assets."""
import sys
from pathlib import Path
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.lesson.lesson_assessment import assess,stroke_number
from scripts.lesson.lesson_plan import steps_for,questions
from scripts.server.hanzi_server import BY_CHAR
from scripts.vision.hanzi_strokes import animation,CACHE,TEXTURES
from PIL import Image

class AssessmentTests(unittest.TestCase):
    def setUp(self):
        self.card=BY_CHAR['水'];self.steps=steps_for(self.card)
        self.stroke=next(s for s in self.steps if s.get('question_index')==0)
        self.scenario=next(s for s in self.steps if s.get('question_index')==1)
    def test_two_questions_per_card(self):
        for c in BY_CHAR.values():
            self.assertEqual(len(questions(c)),2)
            self.assertEqual([s['question_index'] for s in steps_for(c) if 'question_index' in s],[0,1])
    def test_wrong_stroke_is_corrected_and_retried(self):
        for answer in ['7','七画','水有7画','我觉得水有七画']:
            result=assess(self.card,self.stroke,answer)
            self.assertFalse(result['correct']);self.assertFalse(result['advance'])
            self.assertTrue(result['show_strokes']);self.assertIn('有4画，不是7画',result['text'])
    def test_correct_number_variants_advance(self):
        for answer in ['4','四','四画','水有四画','一共有４画']:
            result=assess(self.card,self.stroke,answer)
            self.assertTrue(result['correct']);self.assertTrue(result['advance'])
    def test_unknown_or_ambiguous_number_does_not_advance(self):
        for answer in ['不知道','七画或者四画','不是四画']:
            self.assertFalse(assess(self.card,self.stroke,answer)['advance'])
    def test_follow_along_advances_only_after_reply(self):
        self.assertTrue(assess(self.card,self.steps[1],'读好了')['advance'])
        self.assertFalse(assess(self.card,self.steps[1],'我不会')['advance'])
    def test_scenario_uses_semantic_judge(self):
        yes=lambda *args:(True,'你说的关水龙头能节约用水。')
        no=lambda *args:(False,'一直开着水龙头会浪费水。')
        self.assertTrue(assess(self.card,self.scenario,'关紧水龙头',yes)['advance'])
        self.assertFalse(assess(self.card,self.scenario,'一直开着',no)['advance'])
    def test_scenario_failure_never_becomes_success(self):
        def fail(*args):raise TimeoutError()
        result=assess(self.card,self.scenario,'关紧水龙头',fail)
        self.assertIsNone(result['correct']);self.assertFalse(result['advance'])
        self.assertTrue(result['assessment_unavailable'])
    def test_13_real_animations_match_counts(self):
        for c in BY_CHAR.values():
            meta=animation(c['char']);self.assertEqual(meta['count'],c['strokes'])
            self.assertEqual(meta['duration_ms'],sum(meta['durations_ms']))
            self.assertEqual(len(meta['frames']),len(meta['counts']))
            self.assertTrue(all(Path(name).parts[0]==c['char'] for name in meta['frames']))
            self.assertTrue(all((TEXTURES/name).is_file() for name in meta['frames']))
            with Image.open(CACHE/meta['key']/'stroke.gif') as gif:
                self.assertTrue(gif.is_animated);self.assertGreater(gif.n_frames,c['strokes']);self.assertNotIn('loop',gif.info)

if __name__=='__main__':unittest.main()

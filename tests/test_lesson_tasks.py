"""Checklist completion, including words learned out of script order."""
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.server.hanzi_server import BY_CHAR
from scripts.lesson.lesson_tasks import LessonTasks
from scripts.lesson.tutor_dialogue import dialogue


class LessonTaskTests(unittest.TestCase):
    def setUp(self):
        self.card=BY_CHAR['月']
        self.tasks=LessonTasks(self.card)

    def test_word_choice_finishes_intro_and_chosen_word(self):
        result=self.tasks.finish(self.tasks.steps[2],0)
        self.assertEqual(result['completed_tasks'],['words','word-0'])
        self.assertEqual(result['next_step'],'word-1')

    def test_choosing_second_word_keeps_first_word_pending(self):
        result=self.tasks.finish(self.tasks.steps[2],1)
        self.assertEqual(result['next_step'],'word-0')
        result=self.tasks.finish(self.tasks.steps[3],0)
        self.assertEqual(result['next_step'],'question-0')

    def test_completed_tasks_survive_next_request(self):
        r=dialogue(self.card,'月亮','card',step=self.tasks.steps[2])
        r=dialogue(self.card,'还有','card',step=self.tasks.steps[4],completed_tasks=r['completed_tasks'])
        self.assertEqual(r['completed_tasks'],['words','word-0','word-1'])
        self.assertEqual(r['next_step'],'question-0')

    def test_task_list_rejects_unknown_ids(self):
        tasks=LessonTasks(self.card,['invented',{},'word-0'])
        self.assertEqual(tasks.completed,{'word-0'})

    def test_last_question_completes_reading(self):
        result=self.tasks.finish(self.tasks.steps[-1])
        self.assertEqual(result['next_step'],'complete')

    def test_wrong_answer_does_not_mark_task_complete(self):
        r=dialogue(self.card,'七画','card',step=self.tasks.steps[-2],
            chat=lambda *_:'{"kind":"answer","text":"","completed_word":""}')
        self.assertFalse(r['advance']);self.assertNotIn('completed_tasks',r)


if __name__=='__main__':unittest.main()

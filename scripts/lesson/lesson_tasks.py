"""Explicit task completion and deterministic lesson continuation."""
from scripts.lesson.lesson_plan import steps_for


class LessonTasks:
    def __init__(self,card,completed=()):
        self.steps=steps_for(card)
        self.ids=[s['id'] for s in self.steps]
        self.completed={item for item in completed if isinstance(item,str) and item in self.ids}

    def finish(self,step,word_index=None):
        self.completed.add(step['id'])
        if word_index is not None:
            self.completed.add('word-'+str(word_index))
        # Only skip tasks with recorded completion. Earlier manual navigation
        # does not force the child back to the beginning of the lesson.
        position=self.ids.index(step['id'])
        target=next((key for key in self.ids[position+1:] if key not in self.completed),'complete')
        return {'completed_tasks':[key for key in self.ids if key in self.completed],
                'next_step':target,'tasks':self.snapshot()}

    def snapshot(self):
        return [{'id':s['id'],'label':s['region'],'done':s['id'] in self.completed}
                for s in self.steps]

"""Attention debounce, intervention and recovery without an Isaac dependency."""
import random
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.simulation.child_attention import ChildAttention


class AttentionTests(unittest.TestCase):
    def child(self):
        return ChildAttention({'auto': False}, rng=random.Random(7))

    def advance(self, child, start, seconds):
        for i in range(int(seconds*100)+1):
            child.update(start+i*.01)
        return child.snapshot()

    def test_short_blink_does_not_interrupt_lesson(self):
        child=self.child();child.eyes_closed=True
        self.advance(child,0,.3)
        child.eyes_closed=False
        state=self.advance(child,.3,2.)
        self.assertEqual(state['episode'],0);self.assertFalse(state['intervening'])

    def test_eye_and_gaze_detection_uses_observations_not_script_label(self):
        for field,value,issue in [('eyes_closed',True,'eyes_closed'),('yaw_offset',90.,'looking_away')]:
            child=self.child();setattr(child,field,value)
            state=self.advance(child,0,2.)
            self.assertEqual(state['issue'],issue);self.assertTrue(state['intervening'])
            self.assertEqual(state['episode'],1)

    def test_running_stops_quickly_and_walks_home(self):
        child=self.child();child.command('running',0.)
        self.assertEqual(child.phase,'rising');self.assertEqual(child.speed,0.)
        state=self.advance(child,0,.95)
        self.assertEqual(state['phase'],'reminding');self.assertEqual(state['speed'],0.)
        self.assertGreater(state['position'][0],state['home'][0])
        self.assertIn('不要在教室里跑',state['reminder'])
        state=self.advance(child,.95,8.)
        self.assertEqual(state['phase'],'attentive');self.assertEqual(state['position'],state['home'])
        self.assertFalse(state['intervening']);self.assertEqual(state['episode'],1)
        self.assertEqual(state['posture'],'seated');self.assertEqual(state['sit_fraction'],1.)

    def test_leaving_zone_is_detected_without_running_label(self):
        child=self.child();child.position[0]+=1.
        state=self.advance(child,0,.4)
        self.assertEqual(state['issue'],'out_of_zone')

    def test_repeated_command_cannot_restart_current_correction(self):
        child=self.child();child.command('eyes_closed',0.)
        self.advance(child,0,1.5)
        child.command('running',1.5)
        self.assertEqual(child.phase,'reminding');self.assertEqual(child.issue,'eyes_closed')
        self.assertEqual(self.advance(child,1.5,8.)['episode'],1)

    def test_gaze_returns_to_board_before_resuming(self):
        child=self.child();child.command('looking_away',0.)
        state=self.advance(child,0,7.)
        self.assertEqual(state['phase'],'attentive');self.assertEqual(state['head_yaw'],0.)
        self.assertEqual(state['position'],state['home'])

    def test_auto_can_be_disabled_and_reset_restores_attention(self):
        child=self.child();child.command('auto_on',0.)
        due=child.next_event
        self.assertGreaterEqual(due,90.);self.assertLessEqual(due,180.)
        self.assertEqual(child.update(due-.01)['phase'],'attentive')
        state=child.update(due)
        self.assertNotEqual(state['phase'],'attentive')
        child.command('auto_off',due);child.command('reset',due)
        self.assertGreaterEqual(child.next_event-due,90.)
        state=self.advance(child,due,25.)
        self.assertEqual(state['phase'],'attentive');self.assertFalse(state['auto'])

    def test_avatar_can_reload_an_authored_child_without_duplicate_transforms(self):
        from pxr import Usd, UsdGeom
        from scripts.simulation.child_avatar import ChildAvatar
        stage=Usd.Stage.CreateInMemory();child=self.child()
        first=ChildAvatar(stage);first.update(child.snapshot(),0.)
        stage.SetEditTarget(stage.GetSessionLayer())
        second=ChildAvatar(stage);second.update(child.snapshot(),1.)
        for prim in stage.Traverse():
            if prim.IsA(UsdGeom.Xformable):
                ops=UsdGeom.Xformable(prim).GetOrderedXformOps()
                self.assertEqual(len(ops),len({str(op.GetOpName()) for op in ops}))
        child.command('eyes_closed',0.)
        second.update(child.snapshot(),1.)
        self.assertEqual(UsdGeom.Imageable(stage.GetPrimAtPath('/World/Child/Head/LeftEye')).GetVisibilityAttr().Get(),'invisible')
    def test_seated_child_bends_knees_keeps_feet_on_floor_and_chair_stays_home(self):
        from pxr import Usd, UsdGeom
        from scripts.simulation.child_avatar import ChildAvatar
        stage=Usd.Stage.CreateInMemory();child=self.child();avatar=ChildAvatar(stage)
        avatar.update(child.snapshot(),0.)
        cache=UsdGeom.XformCache()
        def height(path):return cache.GetLocalToWorldTransform(stage.GetPrimAtPath(path)).ExtractTranslation()[2]
        self.assertAlmostEqual(height('/World/Child/LeftLeg'),.28)
        self.assertAlmostEqual(height('/World/Child/LeftLeg/Knee'),.28)
        self.assertAlmostEqual(height('/World/Child/LeftLeg/Knee/Shoe'),.045)
        chair=cache.GetLocalToWorldTransform(stage.GetPrimAtPath('/World/ChildChair'))
        child.command('running',0.)
        avatar.update(child.update(.3),.3)
        self.assertGreater(child.sit_fraction,0.);self.assertLess(child.sit_fraction,1.)
        cache.Clear()
        self.assertAlmostEqual(height('/World/Child/LeftLeg/Knee/Shoe'),.045)
        avatar.update(child.update(.7),.7);cache.Clear()
        self.assertGreaterEqual(height('/World/Child/LeftLeg'),.5)
        self.assertLessEqual(height('/World/Child/LeftLeg'),.515)
        self.assertEqual(cache.GetLocalToWorldTransform(stage.GetPrimAtPath('/World/ChildChair')),chair)


if __name__=='__main__':unittest.main()

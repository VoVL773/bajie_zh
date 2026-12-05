"""Kinematic child and rule-based attention supervisor; no camera inference."""
import math
import random
import uuid

REMINDERS = {
    'eyes_closed': '小朋友，睁开眼睛看看黑板吧，我们一起把这个字学会。',
    'looking_away': '小朋友，把头转回来，眼睛看黑板，八界等你一起听讲。',
    'running': '小朋友，先停下来，不要在教室里跑。慢慢走回小椅子，坐好后我们再继续。',
    'out_of_zone': '小朋友，请慢慢走回小椅子，坐好后看黑板，我们接着学。',
}
LABELS = {'attentive': '坐着听讲', 'eyes_closed': '闭眼走神', 'looking_away': '没有看黑板',
          'running': '乱跑', 'out_of_zone': '离开听讲区', 'reminding': '八界正在提醒',
          'returning': '正在归位', 'rising': '起身离座', 'sitting': '正在坐下'}


class ChildAttention:
    def __init__(self, config=None, now=0., rng=None):
        cfg = config or {}
        self.home = list(cfg.get('home', [.85, -.85]))
        self.position = self.home.copy()
        self.board = list(cfg.get('board', [.05, .85]))
        self.zone_radius = float(cfg.get('zone_radius', .5))
        self.auto = bool(cfg.get('auto', True))
        self.event_interval = tuple(float(v) for v in cfg.get('event_interval_seconds', [90., 180.]))
        if len(self.event_interval) != 2 or not 0 < self.event_interval[0] <= self.event_interval[1]:
            raise ValueError('走神间隔需要两个递增的正数（秒）')
        self.rng = rng or random.Random()
        self.run_id = uuid.uuid4().hex
        self.episode = 0
        self.phase = 'attentive'
        self.behavior = 'attentive'
        self.issue = None
        self.yaw_offset = 0.
        self.eyes_closed = False
        self.speed = 0.
        self.sit_fraction = 1.
        self.last_time = now
        self.phase_start = now
        self.next_event = now + self.rng.uniform(*self.event_interval)
        self.suspect = None
        self.suspect_since = now
        self.reminder = None

    def command(self, action, now):
        if action == 'auto_on':
            self.auto = True
            self.next_event = now + self.rng.uniform(*self.event_interval)
            return
        if action == 'auto_off':
            self.auto = False
            return
        if action == 'reset':
            self.position = self.home.copy()
            self.phase = self.behavior = 'attentive'
            self.eyes_closed = False
            self.yaw_offset = self.speed = 0.
            self.sit_fraction = 1.
            self.issue = self.suspect = None
            self.next_event = now + self.rng.uniform(*self.event_interval)
            return
        if action not in ('eyes_closed', 'looking_away', 'running'):
            raise ValueError('未知小孩行为')
        # Finish a current correction before accepting another distraction.
        if self.phase in ('rising', 'reminding', 'returning', 'sitting'):
            return
        self.behavior = action
        self.phase = 'rising' if action == 'running' else 'distracted'
        self.phase_start = now
        self.eyes_closed = action == 'eyes_closed'
        self.yaw_offset = 100. if action == 'looking_away' else 0.
        self.speed = 0.
        self.suspect = None

    def observe(self):
        """Read simulated world pose, eyelids and gaze, rather than behavior labels."""
        distance = math.dist(self.position, self.home)
        if self.speed > .8:
            return 'running', .15
        if distance > self.zone_radius:
            return 'out_of_zone', .25
        if self.eyes_closed:
            return 'eyes_closed', 1.2
        if abs(self.yaw_offset) > 45.:
            return 'looking_away', 1.8
        return None, 0.

    def update(self, now):
        dt = min(.1, max(0., now - self.last_time))
        self.last_time = now
        if self.phase == 'attentive' and self.auto and now >= self.next_event:
            self.command(self.rng.choice(['eyes_closed', 'looking_away', 'running']), now)
        if self.phase == 'rising':
            self.sit_fraction = max(0., 1. - (now-self.phase_start)/.6)
            if self.sit_fraction == 0.:
                self.phase = 'distracted'
                self.speed = 1.15
        if self.phase == 'distracted' and self.behavior == 'running':
            # Right aisle stays away from robot and board; room bounds are fixed.
            self.position[0] = min(2.25, self.position[0] + self.speed * dt)
            self.position[1] = max(-1.7, self.position[1] - .25 * dt)
        if self.phase in ('attentive', 'distracted'):
            issue, delay = self.observe()
            if issue != self.suspect:
                self.suspect, self.suspect_since = issue, now
            if issue and now - self.suspect_since >= delay:
                self.issue = issue
                self.episode += 1
                self.reminder = REMINDERS[issue]
                self.phase, self.phase_start = 'reminding', now
                self.speed = 0.  # Stop running immediately on the intervention.
        elif self.phase == 'reminding' and now - self.phase_start >= 2.5:
            self.phase, self.phase_start = 'returning', now
            self.eyes_closed = False
        elif self.phase == 'returning':
            distance = math.dist(self.position, self.home)
            step = min(distance, .55 * dt)
            self.speed = .55 if distance > .02 else 0.
            if distance > .001:
                self.position = [p + (h - p) * step / distance for p, h in zip(self.position, self.home)]
            self.yaw_offset *= max(0., 1. - dt * 4.)
            if distance <= .02 and abs(self.yaw_offset) < 2. and now - self.phase_start >= 1.:
                self.position = self.home.copy()
                self.phase = 'sitting'
                self.phase_start = now
                self.speed = self.yaw_offset = 0.
        elif self.phase == 'sitting':
            self.sit_fraction = min(1., self.sit_fraction + dt/.6)
            if self.sit_fraction >= 1.:
                self.phase = self.behavior = 'attentive'
                self.issue = self.suspect = None
                self.next_event = now + self.rng.uniform(*self.event_interval)
        return self.snapshot()

    def snapshot(self):
        yaw = -math.degrees(math.atan2(self.board[0] - self.position[0], self.board[1] - self.position[1]))
        return {'run_id': self.run_id, 'episode': self.episode, 'phase': self.phase,
                'home_yaw': -math.degrees(math.atan2(self.board[0]-self.home[0],self.board[1]-self.home[1])),
                'event_interval_seconds': list(self.event_interval),
                'behavior': self.behavior, 'issue': self.issue, 'auto': self.auto,
                'label': LABELS.get(self.phase, LABELS.get(self.behavior, self.behavior)),
                'position': self.position.copy(), 'home': self.home.copy(),
                'eyes_closed': self.eyes_closed, 'head_yaw': self.yaw_offset,
                'sit_fraction': self.sit_fraction, 'posture': 'seated' if self.sit_fraction>=1. else 'standing',
                'yaw': yaw, 'speed': self.speed, 'zone_radius': self.zone_radius,
                'distance_from_home': math.dist(self.position, self.home),
                'intervening': self.phase in ('reminding', 'returning', 'sitting'),
                'reminder': self.reminder, 'perception': 'simulation_state_rules'}

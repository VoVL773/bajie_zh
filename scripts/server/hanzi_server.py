"""Local character cards, board projection and blind handwriting evaluation."""
import base64
import io
import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import hashlib
import secrets
from functools import lru_cache
from PIL import Image, ImageDraw, ImageFont
from scripts.vision.handwriting_vision import extract_character, encode_png, PIPELINE
from scripts.lesson.lesson_plan import steps_for, questions
from scripts.lesson.lesson_assessment import assess
from scripts.lesson.lesson_tasks import LessonTasks
from scripts.lesson.tutor_dialogue import dialogue
from scripts.lesson.tutor_controls import scene_command, offer_confirmation
from scripts.vision.hanzi_strokes import card_animation, import_gif, CACHE as STROKE_CACHE
from pypinyin import pinyin, Style
from scripts.simulation.pointing_motion import PointingRig
from scripts.voice.lesson_voice import synthesize, AUDIO, RECORDINGS
from scripts.simulation.child_attention import REMINDERS
from scripts.voice.speech_input import transcribe_audio

from scripts.paths import ROOT
WEB_SCRIPTS = {path: path[1:] for path in ['/lesson.js', '/child.js', '/strokes.js', '/handwriting.js', '/handwriting-sync.js', '/speech-input.js']}
LOCK = threading.Lock()
RIG_LOCK = threading.Lock()
LESSON_SESSION = None
LESSON_OFFERS = {}

def child_sim_state():
    path=ROOT/'reports/child-sim-state.json'
    try:state=json.loads(path.read_text())
    except (OSError,ValueError):return {'available':False}
    return {**state,'available':0 <= time.time()-state.get('updated',0) < 4.}

@lru_cache(maxsize=1)
def pointing_rig():
    return PointingRig()

def atomic_state(name, state):
    dest=ROOT/'reports'/name
    tmp=dest.with_suffix('.tmp')
    tmp.write_text(json.dumps(state,ensure_ascii=False))
    tmp.replace(dest)

# Small, curated starter set. Antonyms are only supplied where appropriate.
CARDS = [
    dict(char='山',pinyin='shān',words=['大山','山峰'],strokes=3,meaning='高高隆起的地面。',antonym=None,question='你在哪里见过山？'),
    dict(char='学',pinyin='xué',words=['学习','上学'],strokes=8,meaning='学会新的知识和本领。',antonym=None,question='你最想学会什么本领？'),
    dict(char='大',pinyin='dà',words=['大人','大象'],strokes=3,meaning='说的是大小里的“大”。',antonym='小',question='找一找，什么东西大，什么东西小？'),
    dict(char='小',pinyin='xiǎo',words=['小手','小鸟'],strokes=3,meaning='说的是大小里的“小”。',antonym='大',question='你能用“小”说一个词吗？'),
    dict(char='上',pinyin='shàng',words=['上面','上山'],strokes=3,meaning='说的是位置高的一边。',antonym='下',question='你的头在肩膀的上面还是下面？'),
    dict(char='下',pinyin='xià',words=['下面','下雨'],strokes=3,meaning='说的是位置低的一边。',antonym='上',question='桌子下面有什么？'),
    dict(char='日',pinyin='rì',words=['日出','生日'],strokes=4,meaning='可以指太阳，也可以指一天。',antonym=None,question='你见过早晨的日出吗？'),
    dict(char='月',pinyin='yuè',words=['月亮','月光'],strokes=4,meaning='夜空里的月亮，也可以指月份。',antonym=None,question='你见过什么形状的月亮？'),
    dict(char='木',pinyin='mù',words=['木头','树木'],strokes=4,meaning='和树、木头有关系。',antonym=None,question='家里哪些东西是木头做的？'),
    dict(char='水',pinyin='shuǐ',words=['喝水','河水'],strokes=4,meaning='我们每天都要喝的水。',antonym=None,question='我们可以怎样节约用水？'),
    dict(char='多',pinyin='duō',words=['多少','许多'],strokes=6,meaning='表示数量大。',antonym='少',question='一颗糖和十颗糖，哪边多？'),
    dict(char='少',pinyin='shǎo',words=['多少','少量'],strokes=4,meaning='这里读 shǎo，表示数量小。',antonym='多',question='一支笔和五支笔，哪边少？'),
]
CUSTOM = ROOT / 'config/custom-cards.json'
if CUSTOM.exists():
    overrides = {c['char']:c for c in json.loads(CUSTOM.read_text())}
    CARDS = [overrides.pop(c['char'], c) for c in CARDS] + list(overrides.values())
for c in CARDS:
    c.setdefault('answer', '')
BY_CHAR = {c['char']: c for c in CARDS}
def readings(char):
    if len(char)!=1 or not '\u3400'<=char<='\u9fff':raise ValueError('请填写一个汉字')
    return list(dict.fromkeys(pinyin(char,style=Style.TONE,heteronym=True)[0]))

def font(n):
    return ImageFont.truetype('/usr/share/fonts/truetype/arphic/ukai.ttc', n)
def card_image(c, revealed=(), pointing=None):
    im=Image.new('RGB',(1650,1000),(29,47,46)); d=ImageDraw.Draw(im)
    def text(x,y,s,n=52,color='#f4efd9'): d.text((x,y),s,font=font(n),fill=color)
    text(95,45,'认字小课堂',80); d.line((95,150,1540,150),fill='#e6c866',width=4)
    x,y,w=110,215,420
    d.rectangle((x,y,x+w,y+w),outline='#e1e3d5',width=4)
    for a,b in [((x,y),(x+w,y+w)),((x+w,y),(x,y+w)),((x+w/2,y),(x+w/2,y+w)),((x,y+w/2),(x+w,y+w/2))]:
        # Dashed guide lines.
        for i in range(0,40,2):
            d.line((a[0]+(b[0]-a[0])*i/40,a[1]+(b[1]-a[1])*i/40,a[0]+(b[0]-a[0])*(i+1)/40,a[1]+(b[1]-a[1])*(i+1)/40), fill='#6a807c',width=2)
    d.text((x+w/2,y+w/2),c['char'],font=font(340),fill='#f4efd9',anchor='mm')
    text(640,235,'拼音：'+c['pinyin'],68); text(640,350,'组词：'+'、'.join(c['words']),58)
    text(640,470,c['meaning'],42)
    for i,(q,a) in enumerate(questions(c)):
        line=f'{i+1}. '+q+('  '+a if i in revealed and a else '')
        size=min(48, max(22, int(1420/max(len(line),1))))
        text(110,700+i*90,line,size)
    if pointing:
        px,py=pointing['pixel']
        d.ellipse((px-7,py-7,px+7,py+7),fill='#e6c866')
        # Underline the selected content, keeping ink and the pointer separate.
        left,top,right,bottom=pointing['bbox']
        d.line((left,bottom+8,min(1600,right),bottom+8),fill='#e6c866',width=3)
    return im

def publish(im,kind):
    name=f'board-live-{time.time_ns()}.png'; dest=ROOT/'assets/textures'/name
    im.save(dest)
    state={'texture':name,'kind':kind,'updated':time.time()}
    temp=ROOT/'reports/board-live-state.tmp'; temp.write_text(json.dumps(state)); temp.replace(ROOT/'reports/board-live-state.json')
    # Keep a short tail so the renderer can finish reading previous images.
    files=sorted((ROOT/'assets/textures').glob('board-live-*.png'))
    for p in files[:-20]: p.unlink(missing_ok=True)
    return state

def publish_card(card,revealed=(),pointing=None,play_strokes=None):
    previous_path=ROOT/'reports/board-live-state.json'
    previous=json.loads(previous_path.read_text()) if previous_path.exists() else {}
    state=publish(card_image(card,revealed,pointing),'card')
    state['char']=card['char']
    try:
        meta=card_animation(card)
        if meta['count']!=card['strokes']:raise ValueError(f'标准笔顺有{meta["count"]}画，请先修正卡片笔画数')
        old=previous.get('animation',{})
        if play_strokes is None and old.get('char')==card['char'] and old.get('key')==meta['key']:
            state['animation']=old
        else:state['animation']={**meta,'started':time.time(),'playing':bool(play_strokes)}
    except Exception as error:
        state['animation_error']='笔顺动画暂不可用：'+str(error)
    atomic_state('board-live-state.json',state)
    return state

def decode(data):
    raw=base64.b64decode(data.split(',',1)[-1],validate=True)
    if len(raw)>3_000_000: raise ValueError('图片过大')
    im=Image.open(io.BytesIO(raw)); im.verify()
    im=Image.open(io.BytesIO(raw))
    if im.size!=(1650,1000): raise ValueError('画布尺寸应为 1650 × 1000')
    return im.convert('RGB')

def handwriting_state():
    path=ROOT/'reports/handwriting-state.json'
    return json.loads(path.read_text()) if path.exists() else {'version':0,'paths':[]}

def validate_paths(paths):
    if not isinstance(paths,list) or len(paths)>5000:raise ValueError('笔迹数据无效')
    count=0
    for stroke in paths:
        if not isinstance(stroke,dict):raise ValueError('笔迹数据无效')
        width=stroke.get('width');points=stroke.get('points')
        if not isinstance(width,(int,float)) or not 3<=width<=30 or not isinstance(points,list) or not points:
            raise ValueError('笔迹数据无效')
        count+=len(points)
        if count>100000:raise ValueError('笔迹过多，请清空后重新书写')
        for point in points:
            if not isinstance(point,list) or len(point)!=2 or not all(isinstance(n,(int,float)) for n in point) or not (0<=point[0]<=1650 and 0<=point[1]<=1000):
                raise ValueError('笔迹坐标无效')
    return paths

def stats():
    p=ROOT/'reports/handwriting-tests.jsonl'
    rows=[json.loads(s) for s in p.read_text().splitlines()] if p.exists() else []
    scored=[r for r in rows if r['expected']]
    return {'total':len(scored),'correct':sum(r['correct'] for r in scored),'records':rows[-20:]}

class Handler(BaseHTTPRequestHandler):
    def reply(self,data,status=200):
        raw=json.dumps(data,ensure_ascii=False).encode(); self.send_response(status); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)
    def do_GET(self):
        url=urlparse(self.path)
        if url.path=='/api/child-state':return self.reply(child_sim_state())
        if url.path=='/api/handwriting':
            with LOCK:state=handwriting_state()
            return self.reply(state)
        if url.path.startswith('/attention-audio/'):
            name=url.path.removeprefix('/attention-audio/')
            if Path(name).name!=name or Path(name).stem not in REMINDERS or Path(name).suffix not in ['.mp3','.wav']:
                return self.reply({'error':'提醒录音不存在'},404)
            path=ROOT/'assets/attention-audio'/name
            if not path.is_file():return self.reply({'error':'提醒录音未准备'},404)
            raw=path.read_bytes();self.send_response(200)
            self.send_header('Content-Type','audio/mpeg' if path.suffix=='.mp3' else 'audio/wav')
            self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
        if url.path in ['/projection','/handwriting']:
            raw=(ROOT/'web'/('handwriting.html' if url.path=='/handwriting' else 'projection.html')).read_bytes();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
        if url.path=='/api/projection':
            path=ROOT/'reports/board-live-state.json'
            return self.reply(json.loads(path.read_text()) if path.exists() else {})
        if url.path.startswith('/board-assets/'):
            name=url.path.removeprefix('/board-assets/')
            if not name.startswith('board-live-') or Path(name).name!=name or not name.endswith('.png'):
                return self.reply({'error':'黑板画面不存在'},404)
            path=ROOT/'assets/textures'/name
            if not path.is_file():return self.reply({'error':'黑板画面不存在'},404)
            raw=path.read_bytes();self.send_response(200);self.send_header('Content-Type','image/png');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
        if url.path=='/api/pinyin':
            try:return self.reply({'readings':readings(parse_qs(url.query).get('char',[''])[0])})
            except ValueError as error:return self.reply({'error':str(error)},400)
        if url.path.startswith('/stroke-assets/'):
            parts=url.path.split('/')
            if len(parts)!=4 or len(parts[2])!=18 or any(v not in '0123456789abcdef' for v in parts[2]) or parts[3] not in ['stroke.gif','poster.png']:
                return self.reply({'error':'动画不存在'},404)
            path=STROKE_CACHE/parts[2]/parts[3]
            if not path.is_file():return self.reply({'error':'动画不存在'},404)
            raw=path.read_bytes();self.send_response(200);self.send_header('Content-Type','image/gif' if parts[3]=='stroke.gif' else 'image/png');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
        if url.path=='/api/strokes':
            try:
                char=parse_qs(url.query).get('char',[''])[0]
                c=BY_CHAR[char];meta=card_animation(c)
                if meta['count']!=c['strokes']:raise ValueError(f'标准笔顺有{meta["count"]}画，请先修正卡片笔画数')
                return self.reply(meta)
            except Exception as error:return self.reply({'error':'笔顺动画暂不可用：'+str(error)},400)
        if self.path.startswith('/lesson-audio/'):
            name=self.path.removeprefix('/lesson-audio/')
            if Path(name).name!=name or not (AUDIO/name).is_file():return self.reply({'error':'录音不存在'},404)
            raw=(AUDIO/name).read_bytes();self.send_response(200)
            self.send_header('Content-Type','audio/wav' if name.endswith('.wav') else 'audio/mpeg' if name.endswith('.mp3') else 'audio/webm' if name.endswith('.webm') else 'audio/ogg')
            self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
        if self.path=='/api/sim-state':
            path=ROOT/'reports/lesson-sim-state.json'
            return self.reply(json.loads(path.read_text()) if path.exists() else {})
        if url.path in WEB_SCRIPTS:
            raw=(ROOT/'web'/WEB_SCRIPTS[url.path]).read_bytes();self.send_response(200);self.send_header('Cache-Control','no-store');self.send_header('Content-Type','text/javascript; charset=utf-8');self.end_headers();self.wfile.write(raw);return
        if self.path=='/api/cards': return self.reply(CARDS)
        if self.path=='/api/stats': return self.reply(stats())
        if url.path in ['/', '/index.html']:
            raw=(ROOT/'web/index.html').read_bytes(); self.send_response(200); self.send_header('Content-Type','text/html; charset=utf-8'); self.end_headers(); self.wfile.write(raw); return
        self.reply({'error':'没有这个页面'},404)
    def do_POST(self):
        global LESSON_SESSION
        try:
            size=int(self.headers.get('Content-Length','0'))
            if not 0<size<4_100_000: raise ValueError('请求大小不正确')
            data=json.loads(self.rfile.read(size))
            if self.path=='/api/transcribe':
                return self.reply(transcribe_audio(data.get('audio')))
            if self.path=='/api/child-command':
                state=child_sim_state()
                if not state['available']:raise ValueError('小孩仿真尚未运行，请启动或重启 Isaac Sim')
                action=data.get('action')
                if action not in ['eyes_closed','looking_away','running','reset','auto_on','auto_off']:
                    raise ValueError('未知小孩行为')
                command={'id':secrets.token_hex(12),'time':time.time(),'run_id':state['run_id'],'action':action}
                with LOCK:atomic_state('child-command.json',command)
                return self.reply({'accepted':True,'command':command})
            if self.path=='/api/child-reminder':
                issue=data.get('issue')
                if issue not in REMINDERS:raise ValueError('未知提醒类型')
                voice=None
                for extension in ['.mp3','.wav']:
                    name=issue+extension
                    if (ROOT/'assets/attention-audio'/name).is_file():
                        voice={'url':'/attention-audio/'+name,'note':'本地课堂提醒录音，无需在线合成'}
                        break
                return self.reply({'text':REMINDERS[issue],'audio':voice})
            if self.path=='/api/dialogue':
                c=BY_CHAR.get(data.get('char')) or next(iter(BY_CHAR.values()),None)
                if c is None:raise ValueError('还没有汉字卡片，请先到卡片管理添加一张')
                answer=str(data.get('answer','')).strip()[:120]
                if not answer:raise ValueError('先写下想对八界说的话吧')
                action=scene_command(answer,CARDS)
                offer_reply=None
                if not action and data.get('offer'):
                    confirmation=offer_confirmation(answer)
                    if confirmation is not None:
                        with LOCK:offer=LESSON_OFFERS.pop(str(data['offer']),None)
                        same_image=offer and offer['image']==hashlib.sha256(str(data.get('image','')).encode()).hexdigest()
                        if not offer or offer['expires']<time.time() or not same_image or data.get('board_kind')!='write':
                            offer_reply='黑板内容可能变了，让我重新认一认，再决定讲哪个字吧。'
                        elif confirmation:
                            action={'kind':'card','char':offer['char'],'teach':True}
                        else:offer_reply='好呀，那我们先不讲。黑板上的字会保留，想听讲解时再告诉我。'
                if offer_reply:
                    result={'text':offer_reply,'dialogue':True,'advance':False,'correct':None,'clear_offer':True}
                    if data.get('sound',True):
                        try:result['audio']=synthesize(c['char'],{'id':'dialogue','speech':offer_reply})
                        except Exception as error:result['audio_error']=str(error)
                    return self.reply(result)
                if action:
                    with LOCK:LESSON_OFFERS.pop(str(data.get('offer','')),None)
                    with LOCK:
                        LESSON_SESSION=None
                        atomic_state('lesson-command.json',{'id':str(time.time_ns()),'stop':True})
                        if action['kind']=='write':
                            board=publish(Image.new('RGB',(1650,1000),'#1d2f2e'),'handwriting')
                            atomic_state('handwriting-state.json',{**board,'version':handwriting_state()['version']+1,'paths':[],'source':''})
                            text='好呀，黑板已经擦干净了。请家长在黑板上写一个字，写好后我来认一认、讲一讲。'
                            result={'action':'write'}
                        else:
                            selected=BY_CHAR[action['char']]
                            board=publish_card(selected,play_strokes=False)
                            text=(f'好呀，我随机抽到了“{selected["char"]}”！' if action.get('random') else f'好呀，我们来看看“{selected["char"]}”。')+('我们一起来认识它。' if action['teach'] else '你想先看看什么？')
                            result={'action':'card','card':selected,'teach':action['teach']}
                    result.update(text=text,board=board,dialogue=True,advance=False,correct=None)
                    if data.get('sound',True):
                        try:result['audio']=synthesize(c['char'],{'id':'dialogue','speech':text})
                        except Exception as error:result['audio_error']=str(error)
                    return self.reply(result)
                step=None
                if data.get('step'):
                    with LOCK:
                        if not data.get('session') or data['session']!=LESSON_SESSION:raise ValueError('讲解已停止，可以直接聊天或重新开始讲解')
                    step=next((s for s in steps_for(c) if s['id']==data['step']),None)
                    if not step:raise ValueError('讲解步骤不存在')
                kind=data.get('board_kind','none')
                if kind not in ['none','card','write']:raise ValueError('黑板状态无效')
                image=decode(data['image']) if kind=='write' and data.get('image') else None
                history=data.get('history',[])
                if not isinstance(history,list):raise ValueError('对话历史无效')
                completed=data.get('completed_tasks',[])
                if not isinstance(completed,list) or len(completed)>128:raise ValueError('课堂任务清单无效')
                result=dialogue(c,answer,kind,history,step,image,completed_tasks=completed)
                recognized=result.get('recognized')
                if recognized in BY_CHAR and image is not None and (result.get('teach_requested') or data.get('project_recognized')):
                    selected=BY_CHAR[recognized]
                    with LOCK:
                        LESSON_SESSION=None
                        LESSON_OFFERS.pop(str(data.get('offer','')),None)
                        atomic_state('lesson-command.json',{'id':str(time.time_ns()),'stop':True})
                        board=publish_card(selected,play_strokes=False)
                    result.update(action='card',card=selected,teach=bool(result.get('teach_requested')),board=board,clear_offer=True,
                                  text=f'这个看起来是“{recognized}”，'+('我们一起来认识它。' if result.get('teach_requested') else '详细信息已经显示在投屏上了。'))
                    step=None
                elif recognized in BY_CHAR and image is not None:
                    offer_token=secrets.token_urlsafe(24)
                    with LOCK:
                        for old in list(LESSON_OFFERS):
                            if LESSON_OFFERS[old]['expires']<time.time() or len(LESSON_OFFERS)>=128:LESSON_OFFERS.pop(old,None)
                        LESSON_OFFERS.pop(str(data.get('offer','')),None)
                        LESSON_OFFERS[offer_token]={'char':recognized,'expires':time.time()+600,
                                                   'image':hashlib.sha256(str(data['image']).encode()).hexdigest()}
                    result['offer']=offer_token
                elif recognized:
                    result['clear_offer']=True
                    if len(recognized)==1:
                        result['text']=f'这个看起来是“{recognized}”，不过还没有它的讲解卡片。可以先添加卡片，再来一起学。'
                if data.get('sound',True):
                    try:result['audio']=synthesize(c['char'],{'id':'dialogue','speech':result['text']})
                    except Exception as error:result['audio_error']=str(error)
                if step:
                    with LOCK:
                        if data['session']!=LESSON_SESSION:raise ValueError('讲解已停止，可以直接聊天或重新开始讲解')
                        if result['show_strokes']:result['board']=publish_card(c,data.get('revealed',[]),step,play_strokes=True)
                return self.reply(result)
            if self.path=='/api/lesson':
                c=BY_CHAR[data['char']]
                with LOCK: LESSON_SESSION=str(time.time_ns())
                return self.reply({'char':c['char'],'steps':steps_for(c),'tasks':LessonTasks(c).snapshot(),'session':LESSON_SESSION})
            if self.path=='/api/lesson/stop':
                with LOCK:
                    LESSON_SESSION=None
                    atomic_state('lesson-command.json',{'id':str(time.time_ns()),'stop':True})
                return self.reply({'stopped':True})
            if self.path in ['/api/lesson/step','/api/lesson/audio','/api/lesson/recording','/api/lesson/reply']:
                c=BY_CHAR[data['char']];steps=steps_for(c)
                step=next((s for s in steps if s['id']==data.get('step')),None)
                if not step:raise ValueError('讲解步骤不存在')
                if self.path=='/api/lesson/audio':return self.reply(synthesize(c['char'],step))
                if self.path=='/api/lesson/recording':
                    raw=base64.b64decode(data['audio'].split(',',1)[-1],validate=True)
                    ext=data.get('extension','')
                    if ext not in ['wav','mp3','ogg','webm'] or not 100<=len(raw)<=2_500_000:raise ValueError('请上传 2.5 MB 以内的 WAV、MP3、OGG 或 WebM 录音')
                    valid=(raw.startswith(b'RIFF') and raw[8:12]==b'WAVE') if ext=='wav' else raw.startswith(b'OggS') if ext=='ogg' else raw.startswith(bytes.fromhex('1a45dfa3')) if ext=='webm' else raw.startswith(b'ID3') or (raw[0]==255 and raw[1]&224==224)
                    if not valid:raise ValueError('录音文件格式与扩展名不一致')
                    name='recording-'+hashlib.sha256(raw).hexdigest()[:24]+'.'+ext
                    with LOCK:
                        (AUDIO/name).write_bytes(raw)
                        records=json.loads(RECORDINGS.read_text()) if RECORDINGS.exists() else {}
                        records[c['char']+':'+step['id']]=name
                        tmp=RECORDINGS.with_suffix('.tmp');tmp.write_text(json.dumps(records,ensure_ascii=False,indent=2));tmp.replace(RECORDINGS)
                    return self.reply({'saved':True})
                if self.path=='/api/lesson/reply':
                    answer=str(data.get('answer','')).strip()[:120]
                    if not answer:raise ValueError('先写下小朋友的回答吧')
                    with LOCK:
                        if not data.get('session') or data['session']!=LESSON_SESSION:raise ValueError('讲解已停止，请重新开始')
                    result=assess(c,step,answer)
                    response=dict(step,id='reply-'+step['id'],text=result['text'],speech=result['text'],spelling=[])
                    try:result['audio']=synthesize(c['char'],response)
                    except Exception as error:result['audio_error']=str(error)
                    with LOCK:
                        if data['session']!=LESSON_SESSION:raise ValueError('讲解已停止，请重新开始')
                        if result['show_strokes']:
                            result['board']=publish_card(c,data.get('revealed',[]),step,play_strokes=True)
                    return self.reply(result)
                px,py=step['pixel']
                with RIG_LOCK:
                    rig=pointing_rig();cfg=rig.cfg;x,y,z=cfg['board_center'];w,h=cfg['board_size']
                    target=[x+(px/1650-.5)*w,y-.07,z+(.5-py/1000)*h]
                    pose=rig.solve(target)
                command={'id':str(time.time_ns()),'char':c['char'],'step':step['id'],'pose':pose,'duration':1.1,'text':step['text']}
                with LOCK:
                    if not data.get('session') or data['session']!=LESSON_SESSION: raise ValueError('讲解已停止，请重新开始')
                    board=publish_card(c,data.get('revealed',[]),step,True if step['id']=='character' else None)
                    atomic_state('lesson-command.json',command)
                return self.reply({'command':command,'step':step,'board':board})
            if self.path=='/api/cards':
                c={k:str(data.get(k,'')).strip() for k in ['char','pinyin','meaning','question','answer']}
                if len(c['char'])!=1 or not '\u3400'<=c['char']<='\u9fff': raise ValueError('请填写一个汉字')
                if c['char'] in BY_CHAR and not data.get('update'): raise ValueError('这个汉字已有卡片')
                if not c['pinyin']: c['pinyin']=readings(c['char'])[0]
                c['strokes']=int(data['strokes'])
                if not 1<=c['strokes']<=64: raise ValueError('笔画数应为 1～64')
                c['words']=[w.strip() for w in str(data.get('words','')).replace('，','、').split('、') if w.strip()]
                c['antonym']=str(data.get('antonym','')).strip() or None
                if any(len(str(v))>80 for v in c.values()) or len('、'.join(c['words']))>24: raise ValueError('内容太长，请用简短的文字')
                if not c['words'] or any(not c[k] for k in ['meaning','question','answer']):
                    raise ValueError('请填写组词、解释、场景问题和开放参考答案')
                if data.get('gif'):
                    raw=base64.b64decode(str(data['gif']).split(',',1)[-1],validate=True)
                    c['gif_key']=import_gif(raw,c['char'],c['strokes'])
                elif data.get('update') and BY_CHAR.get(c['char'],{}).get('gif_key'):
                    c['gif_key']=BY_CHAR[c['char']]['gif_key']
                elif not data.get('update'):
                    raise ValueError('创建卡片时请上传这个汉字的 GIF 动图')
                with LOCK:
                    if c['char'] in BY_CHAR and not data.get('update'): raise ValueError('这个汉字已有卡片')
                    custom=json.loads(CUSTOM.read_text()) if CUSTOM.exists() else []
                    custom=[old for old in custom if old['char']!=c['char']]
                    custom.append(c)
                    tmp=CUSTOM.with_suffix('.tmp'); tmp.write_text(json.dumps(custom,ensure_ascii=False,indent=2)); tmp.replace(CUSTOM)
                    if c['char'] in BY_CHAR:
                        CARDS[CARDS.index(BY_CHAR[c['char']])]=c
                    else:
                        CARDS.append(c)
                    BY_CHAR[c['char']]=c
                return self.reply(c)
            if self.path in ['/api/project','/api/strokes/replay']:
                with LOCK: result=publish_card(BY_CHAR[data['char']],data.get('revealed',[]),play_strokes=self.path=='/api/strokes/replay')
                return self.reply(result)
            if self.path=='/api/write':
                im=decode(data['image'])
                paths=validate_paths(data['paths']) if 'paths' in data else None
                with LOCK:
                    LESSON_SESSION=None
                    atomic_state('lesson-command.json',{'id':str(time.time_ns()),'stop':True})
                    result=publish(im,'handwriting')
                    shared={**result,'version':handwriting_state()['version']+1,'paths':paths,'source':str(data.get('source',''))[:128]}
                    atomic_state('handwriting-state.json',shared)
                    result['version']=shared['version']
                return self.reply(result)
            if self.path=='/api/recognize':
                im=decode(data['image'])
                normalized, extraction = extract_character(im)
                encoded = encode_png(normalized)
                # Expected label is deliberately excluded from the model request.
                payload={'model':'qwen3.5:4b','stream':False,'think':False,'messages':[{'role':'user','content':'识别图片中手写的一个汉字。只输出识别到的一个汉字，不解释。无法辨认时输出“无法辨认”。','images':[encoded]}],'options':{'temperature':0,'num_predict':24,'num_ctx':4096}}
                req=urllib.request.Request(os.environ.get('BAJIE_OLLAMA_URL','http://127.0.0.1:11434')+'/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
                with urllib.request.urlopen(req,timeout=120) as res: out=json.load(res)
                recognized=out['message']['content'].strip().strip('“”\"。 \n')
                expected=data.get('expected','')
                if expected and expected not in BY_CHAR: raise ValueError('请选择目标汉字')
                row={'time':time.time(),'expected':expected,'recognized':recognized,'correct':recognized==expected if expected else None,'source':'网页手写画布','model':'qwen3.5:4b','pipeline':PIPELINE,'extraction':extraction}
                with LOCK:
                    sample=ROOT/'reports/handwriting-samples'; sample.mkdir(exist_ok=True)
                    row['sample']=f'{time.time_ns()}.png'; im.save(sample/row['sample'])
                    row['processed_sample']=row['sample'].replace('.png','-extracted.png')
                    normalized.save(sample/row['processed_sample'])
                    with (ROOT/'reports/handwriting-tests.jsonl').open('a') as f: f.write(json.dumps(row,ensure_ascii=False)+'\n')
                board=None
                if recognized in BY_CHAR:
                    with LOCK:
                        LESSON_SESSION=None
                        atomic_state('lesson-command.json',{'id':str(time.time_ns()),'stop':True})
                        board=publish_card(BY_CHAR[recognized],play_strokes=False)
                return self.reply({'result':row,'stats':stats(),'processed_image':'data:image/png;base64,'+encoded,'board':board})
            self.reply({'error':'未知操作'},404)
        except Exception as e:
            self.reply({'error':str(e)},400)

if __name__=='__main__':
    (ROOT/'reports').mkdir(exist_ok=True)
    print('汉字卡片：http://127.0.0.1:8766',flush=True)
    ThreadingHTTPServer(('127.0.0.1',8766),Handler).serve_forever()

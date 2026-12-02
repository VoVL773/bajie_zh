"""Build local GIFs and matching simulator frames from real stroke outlines.

Data: Hanzi Writer Data 2.0.1 / Make Me a Hanzi (Arphic Public License).
No font reveal or invented stroke paths are used.
"""
from pathlib import Path
from functools import lru_cache
import hashlib
import io
import json
import threading
import urllib.request
from urllib.parse import quote
from xml.sax.saxutils import quoteattr
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageOps
import cairosvg

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'assets/hanzi-strokes'
CACHE=ROOT/'reports/stroke-animations'
TEXTURES=ROOT/'assets/textures'
FONT='/usr/share/fonts/truetype/arphic/ukai.ttc'
BUILD_LOCK=threading.Lock()
DURATION_MS=120


def import_gif(raw, char, count):
    """Validate uploaded animation and export one-shot GIF plus Isaac textures."""
    if len(raw)>3_000_000:raise ValueError('GIF 请小于 3 MB')
    key=hashlib.sha256(raw+char.encode()+str(count).encode()+b'uploaded-once-v1').hexdigest()[:18]
    source=Image.open(io.BytesIO(raw))
    if source.format!='GIF' or not getattr(source,'is_animated',False):
        raise ValueError('请上传真正的多帧 GIF 动图')
    if source.width*source.height>2_000_000 or source.n_frames>400:
        raise ValueError('GIF 尺寸或帧数过大（最多 200 万像素、400 帧）')
    frames=[];durations=[]
    for i in range(source.n_frames):
        source.seek(i)
        frame=Image.new('RGB',(420,460),'#1d2f2e')
        fitted=ImageOps.contain(source.convert('RGBA'),(420,460))
        frame.paste(fitted,((420-fitted.width)//2,(460-fitted.height)//2),fitted)
        frames.append(frame);durations.append(max(20,min(10000,int(source.info.get('duration',100)))))
        if sum(durations)>120000:raise ValueError('GIF 单次时长不能超过两分钟')
    directory=CACHE/key;directory.mkdir(parents=True,exist_ok=True)
    (TEXTURES/char).mkdir(parents=True,exist_ok=True)
    names=[]
    for i,frame in enumerate(frames):
        name=f'{char}/stroke-{key}-{i:03}.png';frame.save(TEXTURES/name);names.append(name)
    # Re-encode without loop extension, even when the supplied GIF loops forever.
    frames[0].save(directory/'stroke.gif',save_all=True,append_images=frames[1:],duration=durations,disposal=2)
    frames[-1].save(directory/'poster.png')
    exports=ROOT/'assets/hanzi-gifs';exports.mkdir(parents=True,exist_ok=True)
    (exports/(char+'.gif')).write_bytes((directory/'stroke.gif').read_bytes())
    meta={'char':char,'key':key,'count':count,'url':f'/stroke-assets/{key}/stroke.gif',
          'poster_url':f'/stroke-assets/{key}/poster.png','frames':names,'durations_ms':durations,
          'counts':[None]*len(frames),'duration_ms':sum(durations),'uploaded':True}
    (directory/'animation.json').write_text(json.dumps(meta,ensure_ascii=False))
    return key


def card_animation(card):
    key=card.get('gif_key')
    if key:
        if len(key)!=18 or any(c not in '0123456789abcdef' for c in key):raise ValueError('GIF 标识无效')
        meta=json.loads((CACHE/key/'animation.json').read_text())
        return {**meta,'char':card['char'],'count':card['strokes']}
    return animation(card['char'])


def stroke_data(char):
    if len(char)!=1 or not '\u3400'<=char<='\u9fff':raise ValueError('需要一个汉字')
    DATA.mkdir(parents=True,exist_ok=True)
    path=DATA/(char+'.json')
    if not path.exists():
        url='https://cdn.jsdelivr.net/npm/hanzi-writer-data@2.0.1/'+quote(char)+'.json'
        with urllib.request.urlopen(url,timeout=12) as response:raw=response.read(300000)
        data=json.loads(raw)
        if not data.get('strokes') or len(data['strokes'])!=len(data.get('medians',[])):
            raise ValueError('缺少可靠的笔顺数据')
        tmp=path.with_suffix('.tmp');tmp.write_bytes(raw);tmp.replace(path)
    return json.loads(path.read_text())


def grid():
    im=Image.new('RGB',(420,420),'#1d2f2e');d=ImageDraw.Draw(im)
    d.rectangle((1,1,418,418),outline='#e1e3d5',width=2)
    for a,b in [((0,0),(420,420)),((420,0),(0,420)),((210,0),(210,420)),((0,210),(420,210))]:
        for i in range(0,40,2):
            d.line(tuple(a[k]+(b[k]-a[k])*i/40 for k in range(2))+tuple(a[k]+(b[k]-a[k])*(i+1)/40 for k in range(2)),fill='#526963',width=1)
    return im


def trace_points(median,fraction):
    points=np.asarray(median,dtype=float);d=np.linalg.norm(np.diff(points,axis=0),axis=1)
    cumulative=np.r_[0,np.cumsum(d)];length=cumulative[-1]*fraction
    out=[points[0]]
    for i,edge in enumerate(d):
        if cumulative[i+1]<=length:out.append(points[i+1])
        else:
            if edge>0:out.append(points[i]+(points[i+1]-points[i])*(length-cumulative[i])/edge)
            break
    return [(float(x)*420/1024,float(900-y)*420/1024) for x,y in out]


@lru_cache(maxsize=128)
def animation(char):
    with BUILD_LOCK:
        data=stroke_data(char)
        key=hashlib.sha256((json.dumps(data)+'stroke-gif-v2-once').encode()).hexdigest()[:18]
        directory=CACHE/key;meta_path=directory/'animation.json'
        if meta_path.exists():return json.loads(meta_path.read_text())
        directory.mkdir(parents=True,exist_ok=True)
        (TEXTURES/char).mkdir(parents=True,exist_ok=True)
        frames=[];durations=[];counts=[]
        completed=grid()
        def append(im,count,duration=DURATION_MS):
            frames.append(im.copy());counts.append(count);durations.append(duration)
        append(completed,0,480)
        for index,(path,median) in enumerate(zip(data['strokes'],data['medians'])):
            svg=f'<svg xmlns="http://www.w3.org/2000/svg" width="420" height="420" viewBox="0 0 1024 1024"><g transform="translate(0,900) scale(1,-1)"><path d={quoteattr(path)} fill="white"/></g></svg>'
            outline=Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode()))).getchannel('A')
            for fraction in np.linspace(.1,1,10):
                mask=Image.new('L',(420,420));draw=ImageDraw.Draw(mask)
                pts=trace_points(median,fraction);radius=34
                draw.line(pts,fill=255,width=2*radius,joint='curve')
                for x,y in pts:draw.ellipse((x-radius,y-radius,x+radius,y+radius),fill=255)
                if fraction==1:mask=outline
                else:mask=ImageChops.multiply(mask,outline)
                im=completed.copy();im.paste('#f0c86b',(0,0,420,420),mask)
                append(im,index+1)
            completed.paste('#f4efd9',(0,0,420,420),outline)
            append(completed,index+1,400)
        append(completed,len(data['strokes']),1800)
        names=[]
        # The exported GIF includes a counter; simulator frames keep the same grid.
        gif_frames=[];font=ImageFont.truetype(FONT,24)
        for im,count in zip(frames,counts):
            frame=Image.new('RGB',(420,460),'#1d2f2e');frame.paste(im,(0,0))
            ImageDraw.Draw(frame).text((210,438),f'第 {count} / {len(data["strokes"])} 画' if count else '看一看，跟着数',font=font,fill='#f0c86b',anchor='mm')
            name=f'{char}/stroke-{key}-{len(gif_frames):03}.png';frame.save(TEXTURES/name);names.append(name)
            gif_frames.append(frame)
        gif_frames[0].save(directory/'stroke.gif',save_all=True,append_images=gif_frames[1:],duration=durations,optimize=False,disposal=2)
        gif_frames[-1].save(directory/'poster.png')
        metadata={'char':char,'key':key,'count':len(data['strokes']),'url':f'/stroke-assets/{key}/stroke.gif','poster_url':f'/stroke-assets/{key}/poster.png','frames':names,'durations_ms':durations,'counts':counts,'duration_ms':sum(durations)}
        meta_path.write_text(json.dumps(metadata,ensure_ascii=False));return metadata


def frame_image(meta,index):
    return Image.open(TEXTURES/meta['frames'][index]).convert('RGB')

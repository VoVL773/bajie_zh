"""Deterministic teaching script and pixel anchors shared with board rendering."""
import unicodedata
from PIL import ImageFont

FONT='/usr/share/fonts/truetype/arphic/ukai.ttc'
# Reviewed starter splits; unknown custom syllables are read whole, not guessed.
SPELLING={
 '山':('sh','ān'),'学':('x','üé'),'大':('d','à'),'小':('x','iǎo'),
 '上':('sh','àng'),'下':('x','ià'),'日':('r','ì'),'月':('yuè',),
 '木':('m','ù'),'水':('sh','uǐ'),'多':('d','uō'),'少':('sh','ǎo'),'天':('t','iān')}

def questions(c):
    out=[(f'“{c["char"]}”有几画？',f'{c["strokes"]}画')]
    out.append((c.get('question') or f'你能用“{c["char"]}”说一句生活中的话吗？',c.get('answer','')))
    return out

def steps_for(c):
    font=ImageFont.truetype(FONT,58)
    def box(text,x,y,size):
        f=ImageFont.truetype(FONT,size)
        a,b,xx,yy=f.getbbox(text)
        return [x+a,y+b,x+xx,y+yy]
    def step(id,text,region,bbox,speech=None,**extra):
        extra.setdefault('wait',True)
        return dict(id=id,text=text,speech=speech or text,region=region,bbox=bbox,
                    pixel=[max(15,bbox[0]-16),min(970,bbox[3]+18)],**extra)
    parts=SPELLING.get(c['char'])
    if parts and ''.join(parts).replace('xü','xu').replace('jü','ju').replace('qü','qu')!=c['pinyin']:
        # Custom edits may change the reading (e.g. 少 shào); don't reuse old split.
        parts=None
    spelling='—'.join(parts)+ '，'+c['pinyin'] if parts and len(parts)>1 else c['pinyin']
    out=[step('character',f'今天我们来认识这个字，{c["char"]}。','汉字',[150,245,490,615]),
         step('pinyin',f'它念：{c["pinyin"]}，{c["char"]}。跟我读一遍吧。','拼音',box(c['pinyin'],640+ImageFont.truetype(FONT,68).getlength('拼音：'),235,68),
              speech=f'它念，{c["char"]}。跟我读一遍，{c["char"]}。',spelling=list(parts or [])),
         step('words','我们来组词。','组词',box('组词：',640,350,58),wait=False)]
    x=640+font.getlength('组词：')
    for i,word in enumerate(c['words']):
        out.append(step(f'word-{i}',('组词有，' if i==0 else '还有，')+word+'。来，跟我读：'+word+'。',word,box(word,x,350,58),word_index=i))
        x+=font.getlength(word+'、')
    for i,(q,a) in enumerate(questions(c)):
        n=min(48,max(22,int(1420/max(len(f'{i+1}. '+q),1))))
        out.append(step(f'question-{i}','请你想一想，'+q,'问题'+str(i+1),box(f'{i+1}. '+q,110,700+i*90,n),question_index=i,wait=True))
    return out

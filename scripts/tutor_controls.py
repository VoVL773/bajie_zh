"""Explicit spoken scene controls, resolved only against available cards."""
import re
from lesson_assessment import STROKE_NAMES


def handwriting_lesson_request(text):
    """Explicitly teach the written character, rather than guess the selected card."""
    if re.search(r'不想|不要|别|不用|不需要|先不',text):return False
    return bool(re.search(r'(?:讲解|讲讲|讲一讲|讲一下|教我|认识|学习).{0,10}(?:我写的|刚写的|手写的|黑板上的|黑板上写的|这个字|这一个字)',text))


def practice_intro(card):
    names=STROKE_NAMES.get(card['char'])
    hint='对照字卡的笔顺，慢慢写一遍。'
    if card['char']=='天' and card['strokes']==4:
        hint='第一笔写上面的短横，第二笔横比它长，接着写撇，最后写捺。'
    elif names and len(names)==card['strokes']:
        hint='第一笔是'+names[0]+'，'+''.join(f'第{i+1}笔是{name}，' for i,name in enumerate(names[1:-1],1))+'最后一笔是'+names[-1]+'。'
    return f'那我们来试着写一写“{card["char"]}”吧。'+hint+'写好了告诉我，我来看看。'


def offer_confirmation(text):
    text=re.sub(r'[\s，。！？、,.!?～~]','',text)
    if re.search(r'不需要|不用|不要|不想|先不|不了|不讲|等一下|等会|不是|认错|错了',text):return False
    if re.fullmatch(r'(?:需要|要|好|好的|好呀|好啊|好哇|好吧|可以|可以呀|可以啊|行|行呀|嗯|嗯嗯|是|是的|对|对的|讲吧|开始吧|讲一下|讲解一下|你讲吧|那你讲吧|需要你讲一下|需要讲解)(?:吧|呀|啊|哦)?',text):return True
    return None


def scene_command(text,cards):
    if re.search(r'(?:不想|不要|别|不用|不切换|不需要).{0,8}(?:手写|写字|练字|黑板|讲|学|投影|切换)',text):return None
    if re.search(r'(?:想|要|准备|开始|切换|换成|打开).{0,6}(?:手写|自己写|写字|练字|空白黑板)|(?:清空|擦掉|擦干净).{0,6}黑板|切换.{0,3}手写模式|自由手写',text):
        return {'kind':'write','free':bool(re.search(r'自由|随便写|换个字',text))}
    if handwriting_lesson_request(text):return None
    # Parse the noun after the verb; substring matching mistakes “一下” for 下.
    match=re.search(r'(?:讲解|讲|学习|学|认识|投影|显示|切换|换成)(?:一下|一学|一遍|一个|个|讲|一讲|为|成|到|这个|汉字|字|“|「|：|:|\s)*([\u3400-\u9fff])',text)
    if not match or match[1] not in {c['char'] for c in cards}:return None
    return {'kind':'card','char':match[1],'teach':bool(re.search(r'讲|学|认识',text))}

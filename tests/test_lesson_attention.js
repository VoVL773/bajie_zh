/* Run the real lesson UI against controlled audio/network timing. */
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');

class Element {
  constructor(){this.children=[];this.textContent='';this.checked=false;this.classList={remove(){},add(){},toggle(){}};}
  append(...nodes){this.children.push(...nodes);}
  replaceChildren(...nodes){this.children=[...nodes];}
  querySelector(){return null;}
  querySelectorAll(selector){return selector==='button'?this.children:[];}
}

const tick=()=>new Promise(resolve=>setImmediate(resolve));
async function flush(){for(let i=0;i<8;i++)await tick();}

async function classroom({correct=true,last=false,wordChoice=false,noFeedback=false,autoIntro=false,sceneAction=false,unselected=false}={}){
  const nodes=new Map(),calls=[];
  const el=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
  class Audio {
    constructor(){this.currentTime=0;audio=this;}
    pause(){}
    async play(){}
  }
  let audio,command=0;
  const steps=[{id:'character',text:'认识日',region:'汉字'},
    {id:'question-0',text:'日有几画？',region:'问题1',question_index:0}];
  if(!last)steps.push({id:'question-1',text:'见过日出吗？',region:'问题2',question_index:1});
  if(wordChoice)steps.splice(1,0,{id:'words',text:'来组词',region:'组词',wait:!autoIntro},
    {id:'word-0',text:'日出',region:'日出',word_index:0},
    {id:'word-1',text:'生日',region:'生日',word_index:1});
  const card={char:'日',words:['日出','生日']};
  const context={window:{},document:{getElementById:el,createElement:()=>new Element(),querySelectorAll:()=>[]},
    Audio,setTimeout,clearTimeout,Promise,Date,console,current:unselected?null:card,cards:[card],revealed:new Set(),
    mode:'card',projected:true,syncing:false,syncTimer:null,paths:[],revision:0,sent:0,
    repaint(){},toast(){},openCard(card,options){calls.push({endpoint:'openCard',options});context.current=card;},canvas:{toDataURL:()=>''},
    button(text,onclick){const b=new Element();b.textContent=text;b.onclick=onclick;return b;},
    async api(endpoint,data){
      calls.push({endpoint,data});
      if(endpoint==='lesson')return {char:'日',session:'session-'+command,steps};
      if(endpoint==='lesson/step')return {command:{id:String(++command)},board:{}};
      if(endpoint==='sim-state')return {id:String(command),status:'arrived'};
      if(endpoint==='lesson/audio')return {url:'/lesson.mp3',note:'lesson'};
      if(endpoint==='child-reminder')return {audio:null};
      if(endpoint==='dialogue'){
        if(sceneAction)return {action:'card',card,teach:false,text:'抽到了日',board:{}};
        return {correct,advance:correct,dialogue:false,next_step:wordChoice?'word-1':undefined,
          text:correct?'答对啦！':'再数一数。',audio:noFeedback?null:{url:'/feedback.mp3',note:'feedback'}};
      }
      return {};
    }};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../web/lesson.js'),'utf8'),context);
  if(unselected)return {context,el,calls};
  await el('lessonStart').onclick();
  if(autoIntro)el('lessonSound').checked=true;
  el('lessonSteps').children.find(b=>b.textContent===(wordChoice?'组词':'问题1')).onclick();await flush();
  const questionCalls=()=>calls.filter(c=>c.endpoint==='lesson/step').map(c=>c.data.step);
  async function answer(){
    el('lessonSound').checked=true;el('childAnswer').value='4';
    const pending=el('childReply').onsubmit({preventDefault(){}});await flush();
    assert.equal(audio.src,'/feedback.mp3','Feedback must still be playing when the reminder arrives');
    return {pending};
  }
  function interrupt(){context.window.handleChildAttention({available:true,run_id:'sim-1',intervening:true,issue:'running',reminder:'先停下来'});}
  function recover(){context.window.handleChildAttention({available:true,run_id:'sim-1',intervening:false,phase:'attentive'});}
  return {context,el,calls,answer,interrupt,recover,questionCalls,audio:()=>audio};
}

test('correct answer interrupted during feedback resumes at the NEXT question',async()=>{
  const c=await classroom();const {pending}=await c.answer();
  c.interrupt();await flush();await pending;c.recover();await flush();
  assert.deepEqual(c.questionCalls(),['character','question-0','question-1']);
  assert.equal(c.el('lessonBadge').textContent,'3 / 3 · 问题2');
  c.audio().onended();await flush();
});

test('accepted reply continues to the next step when feedback finishes',async()=>{
  const c=await classroom();const {pending}=await c.answer();
  c.audio().onended();await flush();
  assert.deepEqual(c.questionCalls(),['character','question-0','question-1']);
  assert.equal(c.el('lessonBadge').textContent,'3 / 3 · 问题2');
  c.audio().onended();await pending;
});

test('last correct answer interrupted during feedback completes reading without clearing the board',async()=>{
  const c=await classroom({last:true});const {pending}=await c.answer();
  c.interrupt();await flush();await pending;c.recover();await flush();
  assert.deepEqual(c.questionCalls(),['character','question-0']);
  assert.equal(c.calls.filter(x=>x.endpoint==='dialogue'&&x.data.answer==='我要手写').length,0);
  assert.equal(c.context.mode,'card');
  assert.equal(c.el('lessonBadge').textContent,'认字完成');
});

test('wrong answer interrupted during feedback stays on the unanswered question',async()=>{
  const c=await classroom({correct:false});const {pending}=await c.answer();
  c.interrupt();await flush();await pending;c.recover();await flush();
  assert.deepEqual(c.questionCalls(),['character','question-0','question-0']);
  c.audio().onended();await flush();
});

test('manual pause preserves a passed question and continues forward only on user resume',async()=>{
  const c=await classroom();const {pending}=await c.answer();
  await c.el('lessonPause').onclick();await pending;
  c.interrupt();await flush();c.recover();await flush();
  assert.deepEqual(c.questionCalls(),['character','question-0']);
  assert.equal(c.el('lessonPause').textContent,'继续');
  c.el('lessonPause').onclick();await flush();
  assert.deepEqual(c.questionCalls(),['character','question-0','question-1']);
  c.audio().onended();await flush();
});

test('stopping during an attention reminder cannot revive the previous course',async()=>{
  const c=await classroom();const {pending}=await c.answer();
  c.interrupt();await flush();await pending;await c.context.window.stopLesson();
  c.recover();await flush();
  assert.deepEqual(c.questionCalls(),['character','question-0']);
  assert.equal(c.el('lessonBadge').textContent,'已停止');
});

test('chosen word is not repeated, including after an attention reminder',async()=>{
  const c=await classroom({wordChoice:true});const {pending}=await c.answer();
  c.interrupt();await flush();await pending;c.recover();await flush();
  assert.deepEqual(c.questionCalls(),['character','words','word-1']);
  assert.ok(c.el('lessonTasks').children.some(item=>item.textContent==='✓ 组词'));
  c.audio().onended();await flush();
});

test('missing feedback audio does not block accepted word progress',async()=>{
  const c=await classroom({wordChoice:true,noFeedback:true});
  c.el('lessonSound').checked=true;c.el('childAnswer').value='日出';
  const pending=c.el('childReply').onsubmit({preventDefault(){}});await flush();
  assert.deepEqual(c.questionCalls(),['character','words','word-1']);
  c.audio().onended();await pending;
});

test('word introduction waits for its audio then reads the first word without a reply',async()=>{
  const c=await classroom({wordChoice:true,autoIntro:true});
  assert.deepEqual(c.questionCalls(),['character','words']);
  c.audio().onended();await flush();
  assert.deepEqual(c.questionCalls(),['character','words','word-0']);
  assert.ok(c.el('lessonTasks').children.some(item=>item.textContent==='✓ 组词'));
  assert.equal(c.calls.filter(x=>x.endpoint==='dialogue').length,0);
  c.audio().onended();await flush();
  assert.deepEqual(c.questionCalls(),['character','words','word-0']);
});

test('last answer completes reading normally without entering handwriting',async()=>{
  const c=await classroom({last:true});const {pending}=await c.answer();
  c.audio().onended();await pending;
  assert.equal(c.el('lessonBadge').textContent,'认字完成');
  assert.equal(c.context.mode,'card');
  assert.equal(c.calls.filter(x=>x.endpoint==='dialogue'&&x.data.answer==='我要手写').length,0);
});

test('first conversation can draw a character without selecting a card or changing view',async()=>{
  const c=await classroom({sceneAction:true,unselected:true});
  assert.equal(c.el('childAnswer').disabled,false);
  c.el('childAnswer').value='我们来学汉字吧';
  await c.el('childReply').onsubmit({preventDefault(){}});
  const selected=c.calls.find(call=>call.endpoint==='openCard');
  assert.equal(selected.options.view,null);
  assert.equal(selected.options.keepChat,true);
  assert.equal(c.context.current.char,'日');
  assert.equal(c.el('lessonChat').children.length,2);
});

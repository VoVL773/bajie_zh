/* Narration follows the same step plan and anchors as the simulator. */
(() => {
  let plan=null,index=-1,token=0,busy=false,paused=false,started=false,answerGate=false,completedStep=null;
  let chatHistory=[],pendingOffer=null,practiceChar=null,taughtChar=null;
  let childHold=false,childRecovered=false,childResume=null,childSpeech=Promise.resolve(),childRun=null;
  let audio=new Audio(),finishAudio=null,lastRecognized='',pendingStop=Promise.resolve();
  const el=id=>document.getElementById(id);
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  function message(text,child=false,action='') {
    chatHistory.push({role:child?'user':'assistant',content:text});chatHistory=chatHistory.slice(-12);
    const box=el('lessonChat');box.querySelector('.chatHint')?.remove();
    const bubble=document.createElement('div');bubble.className='bubble'+(child?' child':'');
    const who=document.createElement('small');who.textContent=child?'小朋友':'八界'+(action?' · '+action:'');
    const content=document.createElement('span');content.textContent=text;bubble.append(who,content);box.append(bubble);box.scrollTop=box.scrollHeight;
  }
  function cancelAudio(){audio.pause();audio.currentTime=0;if(finishAudio){finishAudio(false);finishAudio=null}}
  function controls(){const active=!!plan&&index>=0;el('lessonStart').disabled=busy;el('lessonPause').disabled=!active;el('lessonPause').textContent=paused?'继续':'暂停';el('lessonNext').disabled=!active||busy||paused||answerGate||index>=plan.steps.length-1;el('lessonReplay').disabled=!active||busy;el('lessonStop').disabled=!started;el('recordingButton').disabled=!active||busy;el('sendChild').disabled=!current||busy;el('childAnswer').disabled=!current||busy;if(childHold){['lessonStart','lessonPause','lessonNext','lessonReplay','recordingButton','sendChild','childAnswer'].forEach(id=>el(id).disabled=true);}el('lessonSteps').querySelectorAll('button').forEach(b=>b.disabled=childHold);}
  function highlight(s){document.querySelectorAll('.speaking-target').forEach(n=>n.classList.remove('speaking-target'));let target=s.id==='character'?el('bigchar'):s.id==='pinyin'?el('pinyin'):s.id==='words'?el('words'):s.word_index!==undefined?el('words').children[s.word_index]:s.question_index!==undefined?el('questions').children[s.question_index]:null;target?.classList.add('speaking-target');el('lessonSteps').querySelectorAll('button').forEach((b,i)=>b.classList.toggle('active',i===index));}
  window.stopLesson=async()=>{if(!started&&!busy)return pendingStop;token++;started=false;answerGate=false;completedStep=null;busy=false;paused=false;cancelAudio();document.querySelectorAll('.speaking-target').forEach(n=>n.classList.remove('speaking-target'));el('lessonStatus').textContent='讲解已停止，可以继续选字或写字。';el('lessonBadge').textContent='已停止';index=-1;plan=null;el('lessonSteps').replaceChildren();controls();pendingStop=api('lesson/stop',{}).catch(e=>toast(e.message));await pendingStop};
  async function waitForPoint(id,t){const deadline=Date.now()+6500;while(Date.now()<deadline&&t===token){const state=await api('sim-state');if(state.id===id&&state.status==='blocked')throw Error('过渡动作会碰到机身，仿真已停止移动，请换一个讲解位置');if(state.id===id&&state.status==='arrived')return true;await sleep(180)}return false}
  async function play(voice,t){if(t!==token)return false;el('voiceNote').textContent=voice.note;if(!el('lessonSound').checked)return true;audio.src=voice.url;const ended=new Promise(resolve=>{finishAudio=resolve;audio.onended=()=>{finishAudio=null;resolve(true)};audio.onerror=()=>{finishAudio=null;resolve(false)}});try{await audio.play()}catch(e){cancelAudio();el('lessonStatus').textContent='声音未能播放，点“重听本句”再试，或关闭朗读继续看字幕。';return false}return ended}
  async function runStep(next,t){if(!plan||t!==token||next<0||next>=plan.steps.length)return;cancelAudio();completedStep=null;index=next;answerGate=plan.steps[index].question_index!==undefined;busy=true;paused=false;started=true;controls();const s=plan.steps[index];highlight(s);el('lessonBadge').textContent=`${index+1} / ${plan.steps.length} · ${s.region}`;el('lessonStatus').textContent='八界正在指向'+s.region+'的左下方…';let arrived=false;
    try{
      const command=await api('lesson/step',{char:plan.char,step:s.id,session:plan.session,revealed:[...revealed]});if(t!==token)return;
      mode='card';projected=true;window.applyBoardStrokes?.(plan.char,command.board?.animation);
      const results=await Promise.allSettled([waitForPoint(command.command.id,t),api('lesson/audio',{char:plan.char,step:s.id})]);if(t!==token)return;
      if(results[0].status==='rejected')throw results[0].reason;
      arrived=results[0].value;
      message(s.text,false,'指向'+s.region+'左下方');el('lessonStatus').textContent=arrived?'八界正在讲解…':'仿真未确认到位，当前继续网页讲解。';
      let played=false;
      if(results[1].status==='fulfilled')played=await play(results[1].value,t);else{el('voiceNote').textContent='语音暂不可用，可上传本句录音；字幕仍可使用。';played=!el('lessonSound').checked;}
      if(t!==token)return;busy=false;controls();
      if(!played){el('lessonStatus').textContent='本句声音未播放，点“重听本句”或“下一步”继续。';return}
      el('lessonStatus').textContent=answerGate?'轮到你回答啦！答对后八界会接着讲；答错也没关系，我们一起看一看。':'跟读后输入“读好了”，八界会接着讲；也可以点“下一步”。';
    }catch(e){if(t===token){busy=false;controls();el('lessonStatus').textContent='讲解暂停：'+e.message}}
  }
  async function start(options={}){if(childHold)return;pendingOffer=null;practiceChar=null;taughtChar=current.char;await window.stopLesson();const t=++token;busy=true;controls();el('lessonStatus').textContent='正在准备今天的小课堂…';try{const p=await api('lesson',{char:current.char});if(t!==token)return;plan=p;started=true;revealed.clear();el('questions').querySelectorAll('.answer').forEach(n=>n.hidden=true);el('questions').querySelectorAll('button').forEach(n=>n.textContent='点击看答案');if(!options.keepChat){chatHistory=[];el('lessonChat').replaceChildren()}el('lessonSteps').replaceChildren();el('words').replaceChildren();for(const w of current.words){const span=document.createElement('span');span.className='spokenWord';span.textContent=w;el('words').append(span)}plan.steps.forEach((s,i)=>{const b=button(s.region,()=>{token++;cancelAudio();runStep(i,token)});el('lessonSteps').append(b)});mode='card';clearTimeout(syncTimer);while(syncing&&t===token)await sleep(80);if(t===token)await runStep(0,t)}catch(e){if(t===token){busy=false;controls();toast(e.message)}}}
  async function releaseChildHold(){
    if(!childHold||!childRecovered)return;
    childHold=false;childRecovered=false;const resume=childResume;childResume=null;
    if(resume&&plan===resume.plan&&index===resume.index&&started&&paused){
      const t=++token;busy=true;controls();
      try{const p=await api('lesson',{char:plan.char});if(t!==token||childHold)return;plan.session=p.session;paused=false;
        if(completedStep?.plan===plan&&completedStep.index===index){message('回来啦，刚才已经答对了，我们接着往下学。');await continueAfterAnswer(t);}
        else{message('回来啦，眼睛看黑板，我们接着刚才这一句。');await runStep(index,t);}}
      catch(e){if(t===token){busy=false;controls();el('lessonStatus').textContent='小朋友已归位，恢复讲解失败：'+e.message;}}
    }else{controls();el('lessonStatus').textContent='小朋友已归位，可以继续听讲。';}
  }
  window.handleChildAttention=state=>{
    if(!state.available)return;
    if(childRun!==state.run_id){childRun=state.run_id;}
    if(state.intervening&&!childHold){
      childHold=true;childRecovered=false;childResume=plan&&index>=0&&started&&!paused?{plan,index}:null;
      const t=++token;cancelAudio();busy=false;if(plan&&index>=0)paused=true;controls();
      el('lessonStatus').textContent='八界暂停讲解，提醒小朋友归位、看黑板。';
      message(state.reminder,false,'课堂提醒');
      childSpeech=(async()=>{
        try{
          const [,r]=await Promise.all([api('lesson/stop',{}),api('child-reminder',{issue:state.issue})]);
          if(t===token&&r.audio)await play(r.audio,t);
          else if(!r.audio)el('voiceNote').textContent='提醒录音未准备，当前显示文字提醒。';
        }catch(e){childResume=null;el('lessonStatus').textContent='课堂已暂停：'+e.message;}
      })();
      childSpeech.finally(()=>{if(childRecovered)releaseChildHold();});
    }else if(childHold&&!state.intervening&&state.phase==='attentive'){
      childRecovered=true;childSpeech.then(()=>releaseChildHold());
    }
  };
  async function continueAfterAnswer(t){
    if(!plan||t!==token||childHold)return;
    if(index<plan.steps.length-1){await runStep(index+1,t);return;}
    const char=plan.char;
    const practice=await api('dialogue',{char,answer:'我要手写',taught_char:char,sound:el('lessonSound').checked});
    if(t===token)await applySceneAction(practice);
  }
  el('lessonStart').onclick=()=>start();
  el('lessonStop').onclick=()=>window.stopLesson();
  el('lessonPause').onclick=async()=>{if(!plan||index<0)return;if(paused){paused=false;const t=++token;if(completedStep?.plan===plan&&completedStep.index===index)continueAfterAnswer(t);else runStep(index,t)}else{token++;cancelAudio();busy=false;paused=true;controls();el('lessonStatus').textContent='已暂停。点“继续”将从本句重新讲。';await api('lesson/stop',{});const p=await api('lesson',{char:plan.char});plan.session=p.session;}};
  el('lessonNext').onclick=()=>{if(answerGate||busy||paused)return;token++;cancelAudio();runStep(index+1,token)};
  el('lessonReplay').onclick=()=>{token++;cancelAudio();runStep(index,token)};
  async function applySceneAction(r){pendingOffer=null;
        await window.stopLesson();
        if(r.action==='card'){practiceChar=null;taughtChar=null;openCard(r.card,{keepChat:true});mode='card';projected=true;window.applyBoardStrokes?.(r.card.char,r.board?.animation)}
        else{practiceChar=r.practice_char||null;taughtChar=practiceChar;clearTimeout(syncTimer);paths=[];repaint();mode='write';projected=false;revision++;sent=revision;el('lessonBadge').textContent=practiceChar?'练写 · '+practiceChar:'自由手写';el('recognition').textContent=practiceChar?'照着字卡，试着写一写“'+practiceChar+'”吧。':'黑板已清空，写一个新的字吧。';el('extractionPreview').hidden=true;}
        const actionToken=token;busy=true;controls();message(r.text);if(r.audio)await play(r.audio,actionToken);
        if(actionToken!==token)return;busy=false;controls();
        if(r.action==='card'&&r.teach){await start({keepChat:true});return}
        el('lessonStatus').textContent=r.action==='write'?(practiceChar?'正在练写“'+practiceChar+'”，写好后告诉八界。':'轮到你写字啦，写好后告诉八界。'):'投影已切换，可以继续和八界聊天。';return;
  }
  el('childReply').onsubmit=async e=>{
    e.preventDefault();if(!current||busy||childHold)return;
    const answer=el('childAnswer').value.trim();if(!answer)return;
    const active=!!plan&&index>=0&&!paused;const t=++token,replyIndex=index,step=active?plan.steps[index]:null,char=current.char,history=chatHistory.slice();busy=true;controls();
    message(answer,true);el('childAnswer').value='';el('lessonStatus').textContent='八界正在听你的回答…';
    try{
      const r=await api('dialogue',{char,step:step?.id,answer,session:active?plan.session:undefined,revealed:[...revealed],history,offer:pendingOffer,practice_char:mode==='write'?practiceChar:undefined,taught_char:taughtChar,board_kind:mode==='write'?'write':projected?'card':'none',image:mode==='write'&&paths.length?canvas.toDataURL('image/png'):undefined,sound:el('lessonSound').checked});
      if(t!==token)return;
      if(r.offer)pendingOffer=r.offer;if(r.clear_offer)pendingOffer=null;
      if(r.action){await applySceneAction(r);return}
      message(r.text);if(r.board?.animation)window.applyBoardStrokes?.(char,r.board.animation);
      if(r.processed_image){el('extractedInk').src=r.processed_image;el('extractionPreview').hidden=false;el('recognition').textContent='八界认出来像：'+r.recognized;if(r.practice_review)el('recognizedLesson').hidden=true;else window.offerRecognizedLesson?.(r.recognized)}
      if(r.correct===true)answerGate=false;
      // Commit completion before feedback audio: an attention reminder may cancel it.
      if(r.advance&&r.correct===true&&!r.dialogue)completedStep={plan,index:replyIndex};
      const played=r.audio?await play(r.audio,t):!el('lessonSound').checked;
      if(t!==token)return;
      if(r.dialogue){el('lessonStatus').textContent=r.practice_review?'练写检查完成，黑板会保留；可以修改或继续练习。':active?'可以接着聊，也可以回答当前问题或继续跟读。':'八界在这里，可以继续聊天、问问题，或在黑板上写一写。';if(r.audio_error)el('voiceNote').textContent=r.audio_error;return}
      if(r.advance&&r.correct===true){
        if(!played){el('lessonStatus').textContent='回答正确！语音暂时没播出来，可以点“下一步”继续。';return}
        await continueAfterAnswer(t);
      }else{
        el('lessonStatus').textContent=r.assessment_unavailable?'暂时没能判断，八界会等你，请稍后重试。':r.show_strokes?'点“再看一遍笔顺”，网页和黑板会一起播放；数完再回答吧。':'我们再想一想，八界等你重新回答。';
        if(r.audio_error)el('voiceNote').textContent=r.audio_error+'；可以先看文字和动画。';
      }
    }catch(e){if(t===token){toast(e.message);el('lessonStatus').textContent='这次回答没有处理完成，请再试一次。'}}
    finally{if(t===token){busy=false;controls()}}
  };
  el('recordingButton').onclick=()=>el('recordingFile').click();
  el('recordingFile').onchange=async()=>{const file=el('recordingFile').files[0];if(!file||!plan||index<0)return;if(file.size>2500000){toast('请使用 2.5 MB 以内的录音');return}const char=plan.char,step=plan.steps[index].id;try{const encoded=await new Promise((resolve,reject)=>{const r=new FileReader();r.onload=()=>resolve(r.result);r.onerror=reject;r.readAsDataURL(file)});await api('lesson/recording',{char,step,audio:encoded,extension:file.name.split('.').pop().toLowerCase()});toast('本句录音已保存，点“重听本句”试听');el('voiceNote').textContent='本句已保存上传的录音'}catch(e){toast(e.message)}finally{el('recordingFile').value=''}};
  window.prepareWriting=()=>{pendingOffer=null;practiceChar=taughtChar};
  window.invalidateLessonOffer=()=>{pendingOffer=null};
  window.resetTutorDialogue=()=>{practiceChar=null;taughtChar=null;pendingOffer=null;chatHistory=[];el('lessonChat').replaceChildren();const hint=document.createElement('div');hint.className='chatHint';hint.textContent='可以说“讲一下山”切换字卡，说“我要手写”打开空白黑板，写好后说“帮我看看”。';el('lessonChat').append(hint);controls()};
  controls();
  window.offerRecognizedLesson=character=>{lastRecognized=character;el('recognizedLesson').hidden=!cards.some(c=>c.char===character);el('recognizedLesson').textContent='让八界讲解“'+character+'”';};
  el('recognizedLesson').onclick=async()=>{const c=cards.find(c=>c.char===lastRecognized);if(c){await window.stopLesson();openCard(c);start()}};
})();

/* Speech is a draft input: transcription never sends a chat message. */
(() => {
  const el=id=>document.getElementById(id);
  let recorder=null,stream=null,timer=null,seconds=0,working=false,blocked=false,generation=0,request=null;
  const occupied=()=>working||recorder!==null;
  function status(text,error=false){el('speechStatus').textContent=text;el('speechStatus').dataset.error=String(error);}
  function refresh(){
    const active=recorder?.state==='recording';
    el('speechRecord').disabled=blocked||working;
    el('speechRecord').setAttribute('aria-label',active?'停止录音并识别':'开始语音输入');
    el('speechRecord').setAttribute('aria-pressed',String(!!active));
    el('speechUpload').disabled=blocked||occupied();
    if(occupied())['childAnswer','sendChild','randomLesson'].forEach(id=>el(id).disabled=true);
    else if(!blocked)['childAnswer','sendChild','randomLesson'].forEach(id=>el(id).disabled=false);
  }
  function release(){clearInterval(timer);timer=null;stream?.getTracks().forEach(track=>track.stop());stream=null;}
  function cancel(){
    generation++;request?.abort();request=null;
    if(recorder?.state==='recording')recorder.stop();recorder=null;release();working=false;
    el('speechResult').hidden=true;status('点击麦克风说中文，识别后确认发送');refresh();
  }
  window.cancelVoiceInput=cancel;
  window.voiceInputBusy=occupied;
  window.refreshVoiceInput=refresh;
  window.setVoiceInputBlocked=value=>{blocked=value;if(blocked&&occupied())cancel();refresh();};
  async function transcribe(blob,t){
    if(t!==generation)return;
    working=true;refresh();status('正在本地识别中文，请稍等…');
    try{
      if(blob.size>3000000)throw Error('请使用 3 MB 以内、30 秒以内的录音');
      const encoded=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(reader.result);reader.onerror=()=>reject(Error('录音读取失败'));reader.readAsDataURL(blob);});
      if(t!==generation)return;
      request=new AbortController();
      const response=await fetch('/api/transcribe',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({audio:encoded}),signal:request.signal});
      const result=await response.json();if(t!==generation)return;
      if(!response.ok)throw Error(result.error||'语音识别失败');
      el('speechResult').hidden=false;el('speechTranscript').textContent=result.text||'（没有识别到中文语音）';
      el('speechMetrics').textContent=`${result.model} · 录音 ${result.duration} 秒 · 识别耗时 ${result.elapsed} 秒 · 本地处理`;
      if(!result.text){status('没有听清，请靠近麦克风再说一句。原输入已保留。');return;}
      const input=el('childAnswer'),draft=input.value.trim(),text=(draft?draft+' ':'')+result.text,limit=input.maxLength>0?input.maxLength:120;
      input.value=text.slice(0,limit);
      status(text.length>limit?`识别完成，输入框保留前 ${limit} 字；完整结果可在下方查看，请分句发送。`:'中文已填入输入框，可以修改，点击 ↑ 发送给八界。');
    }catch(error){if(t===generation&&error.name!=='AbortError')status('语音输入未完成：'+error.message,true);}
    finally{if(t===generation){working=false;request=null;refresh();}}
  }
  el('speechRecord').onclick=async()=>{
    if(recorder?.state==='recording'){recorder.stop();return;}
    if(blocked||occupied())return;
    if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder){status('当前浏览器无法录音，请用 Chrome/Edge 打开 localhost，或上传录音测试。',true);return;}
    const t=++generation;working=true;refresh();status('请允许浏览器使用麦克风…');
    try{
      const media=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true},video:false});
      if(t!==generation){media.getTracks().forEach(track=>track.stop());return;}
      stream=media;const parts=[];
      const mime=['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4'].find(type=>MediaRecorder.isTypeSupported(type));
      recorder=new MediaRecorder(stream,mime?{mimeType:mime}:undefined);const capture=recorder;
      capture.ondataavailable=event=>{if(event.data.size)parts.push(event.data);};
      capture.onerror=()=>{cancel();status('麦克风录音中断，请重新尝试。',true);};
      capture.onstop=()=>{
        if(t!==generation)return;
        release();recorder=null;working=true;refresh();
        transcribe(new Blob(parts,{type:capture.mimeType}),t);
      };
      capture.start();working=false;seconds=0;el('speechResult').hidden=true;
      status('正在听… 0 / 30 秒 · 再点麦克风停止');refresh();
      timer=setInterval(()=>{seconds++;status(`正在听… ${seconds} / 30 秒 · 再点麦克风停止`);if(seconds>=30){clearInterval(timer);capture.stop();}},1000);
    }catch(error){
      if(t!==generation)return;
      release();recorder=null;working=false;
      const reasons={NotAllowedError:'麦克风权限未开启，请在浏览器的网站权限里允许使用麦克风。',NotFoundError:'没有找到麦克风，可以连接麦克风或上传录音测试。',NotReadableError:'麦克风被占用，请关闭其他录音应用后再试。'};
      status(reasons[error.name]||'无法开始录音：'+error.message,true);refresh();
    }
  };
  el('speechUpload').onclick=()=>el('speechFile').click();
  el('speechFile').onchange=()=>{
    const file=el('speechFile').files[0];el('speechFile').value='';
    if(!file||blocked||occupied())return;
    el('speechResult').hidden=true;transcribe(file,++generation);
  };
  window.addEventListener('pagehide',cancel);refresh();
})();

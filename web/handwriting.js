/* Standalone view of the shared parent board. */
(() => {
  const el=id=>document.getElementById(id),canvas=el('ink'),ctx=canvas.getContext('2d');
  let paths=[],active=null,pointer=null,revision=0,sent=0,syncing=null,timer=null,busy=false,cards=[],audio=new Audio();
  async function api(path,data){
    const response=await fetch('/api/'+path,data===undefined?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    const result=await response.json();if(!response.ok)throw Error(result.error||'操作失败');return result;
  }
  function controls(){
    el('undo').disabled=busy||!paths.length||pointer!==null;
    el('clear').disabled=busy||pointer!==null;
    el('recognize').disabled=busy||!paths.length||pointer!==null||!cards.length;
  }
  function repaint(){
    ctx.fillStyle='#1d2f2e';ctx.fillRect(0,0,canvas.width,canvas.height);
    for(const path of paths){
      ctx.strokeStyle=ctx.fillStyle='#f6f1da';ctx.lineWidth=path.width;ctx.lineCap=ctx.lineJoin='round';
      ctx.beginPath();ctx.moveTo(...path.points[0]);for(const point of path.points.slice(1))ctx.lineTo(...point);ctx.stroke();
      if(path.points.length===1){ctx.beginPath();ctx.arc(...path.points[0],path.width/2,0,Math.PI*2);ctx.fill();}
    }
    el('placeholder').hidden=paths.length>0;controls();
  }
  function invalidate(){audio.pause();el('result').textContent='';}
  function changed(){
    revision++;invalidate();
    if(!timer)timer=setTimeout(()=>{timer=null;sync().catch(()=>{})},120);repaint();
  }
  async function sync(){
    if(syncing){await syncing;return sync();}
    if(sent===revision)return;
    const version=revision,image=canvas.toDataURL('image/png');
    el('status').textContent='正在同步黑板…';el('retry').hidden=true;
    syncing=api('write',{image,...mirror.payload(paths)});
    try{
      const state=await syncing;mirror.ack(state);sent=version;
      el('status').textContent='笔迹已同步。写好一个字后，点“让八界认字”。';
    }catch(error){el('status').textContent='同步未完成：'+error.message+'，笔迹已保留，请重新同步。';el('retry').hidden=false;throw error;}
    finally{syncing=null;}
    if(sent!==revision)return sync();
  }
  function point(event){const box=canvas.getBoundingClientRect();return [Math.max(0,Math.min(1650,(event.clientX-box.left)*1650/box.width)),Math.max(0,Math.min(1000,(event.clientY-box.top)*1000/box.height))];}
  canvas.onpointerdown=event=>{
    if(busy||pointer!==null||event.button!==0)return;
    invalidate();pointer=event.pointerId;canvas.setPointerCapture(pointer);
    active={width:Number(el('width').value),points:[point(event)]};paths.push(active);repaint();
  };
  canvas.onpointermove=event=>{if(event.pointerId!==pointer||!active)return;active.points.push(point(event));changed();};
  function finish(event){if(event.pointerId!==pointer)return;pointer=null;active=null;changed();}
  canvas.onpointerup=finish;canvas.onpointercancel=finish;canvas.onlostpointercapture=finish;
  el('undo').onclick=()=>{paths.pop();changed();};
  el('clear').onclick=()=>{paths=[];changed();};
  el('retry').onclick=()=>sync().catch(()=>{});
  el('sound').onchange=()=>{if(!el('sound').checked)audio.pause();};
  el('fullscreen').onclick=async()=>{
    try{if(document.fullscreenElement)await document.exitFullscreen();else await document.documentElement.requestFullscreen();}
    catch{el('status').textContent='当前浏览器不支持全屏，可以继续在这里写字。';}
  };
  document.addEventListener('fullscreenchange',()=>{el('fullscreen').textContent=document.fullscreenElement?'退出全屏':'全屏书写';});
  el('recognize').onclick=async()=>{
    if(busy||pointer!==null||!paths.length||!cards.length)return;
    busy=true;controls();invalidate();clearTimeout(timer);timer=null;
    try{
      await sync();el('status').textContent='八界正在看黑板上的字，首次识别可能需要稍等…';
      const result=await api('dialogue',{char:cards[0].char,answer:'认认黑板上的字',board_kind:'write',image:canvas.toDataURL('image/png'),sound:el('sound').checked,project_recognized:true});
      el('result').textContent=result.text;
      el('status').textContent=result.audio_error||(result.action==='card'?'识别完成，投屏已显示汉字详情，当前页面和笔迹已保留。':'识别结束，笔迹已保留。也可以清空后换一个字。');
      if(result.audio&&el('sound').checked){audio.src=result.audio.url;try{await audio.play();}catch{el('status').textContent='识别完成，声音未能播放，可以查看文字结果。';}}
    }catch(error){el('status').textContent='认字未完成：'+error.message+'。笔迹已保留，可以重试。';}
    finally{busy=false;controls();}
  };
  const mirror=window.createHandwritingMirror({isBusy:()=>pointer!==null||busy||!!syncing||sent!==revision,apply:shared=>{paths=shared;revision++;sent=revision;invalidate();repaint();el('status').textContent='已与主界面手写黑板同步，写字、撤销和清空都会自动更新。';}});
  repaint();
  api('cards').then(result=>{cards=result;controls();}).catch(error=>{el('status').textContent='课堂服务连接失败：'+error.message+'，请刷新重试。';});
})();

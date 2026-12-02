/* One-shot GIF and Isaac frames share the same stroke data and start time. */
(() => {
  let generation=0,lastPlayback='',noteTimer;
  function display(char,meta,playing){
    if(current?.char!==char||!meta)return;
    const stamp=playing?char+':'+meta.started:'';
    if(playing&&stamp===lastPlayback)return;
    lastPlayback=stamp;clearTimeout(noteTimer);
    const box=$('bigchar');box.replaceChildren();box.classList.add('has-strokes');
    const img=document.createElement('img');img.alt=`${char}的${playing?'逐笔书写动画':'笔顺示范'}，共${meta.count}画`;
    img.src=playing?meta.url+'?play='+meta.started:meta.poster_url;box.append(img);
    $('strokeNote').textContent=`共 ${meta.count} 画 · ${playing?'跟着动画看一看、数一数':'需要时点击看笔顺'}`;
    if(playing)noteTimer=setTimeout(()=>{if(current?.char===char&&lastPlayback===stamp)$('strokeNote').textContent=`播放完啦，共 ${meta.count} 画 · 可以点按钮再看一遍`},meta.duration_ms);
  }
  window.applyBoardStrokes=(char,meta)=>{
    if(!meta)return;
    const playing=meta.playing&&(Date.now()/1000-meta.started)*1000<meta.duration_ms;
    display(char,meta,playing);
  };
  window.loadStrokeAnimation=async card=>{
    const request=++generation;lastPlayback='';clearTimeout(noteTimer);$('bigchar').classList.remove('has-strokes');
    $('strokeNote').textContent='正在准备笔顺示范…';
    try{const meta=await api('strokes?char='+encodeURIComponent(card.char));if(request===generation&&current?.char===card.char&&!lastPlayback)display(card.char,meta,false)}
    catch(e){if(request===generation)$('strokeNote').textContent=e.message}
  };
  $('replayStrokes').onclick=async()=>{
    if(!current)return;const char=current.char;const b=$('replayStrokes');b.disabled=true;
    try{const board=await api('strokes/replay',{char,revealed:[...revealed]});
      if(current?.char===char){mode='card';projected=true;window.applyBoardStrokes(char,board.animation);if(board.animation_error)toast(board.animation_error)}
    }catch(e){toast(e.message)}finally{b.disabled=false}
  };
})();

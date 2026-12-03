/* One in-flight poll; stale simulator state must never invent a recovery. */
(() => {
  let sending=false,pendingAuto=null;
  const status=document.getElementById('childStatus'),badge=document.getElementById('childBadge');
  const auto=document.getElementById('childAuto'),panel=document.getElementById('childControls');
  let available=false,intervening=false;
  function controls(){panel.querySelectorAll('button').forEach(b=>b.disabled=!available||sending||(intervening&&b.dataset.child!=='reset'));auto.disabled=!available||sending;}
  async function command(action){sending=true;controls();try{await api('child-command',{action});}catch(e){pendingAuto=null;toast(e.message);}finally{sending=false;controls();}}
  panel.querySelectorAll('[data-child]').forEach(b=>b.onclick=()=>command(b.dataset.child));
  auto.onchange=()=>{pendingAuto={value:auto.checked,since:Date.now()};command(auto.checked?'auto_on':'auto_off');};
  async function poll(){
    try{
      const state=await api('child-state');available=state.available;intervening=!!state.intervening;
      badge.textContent=available?state.label:'仿真未连接';
      if(available){if(pendingAuto&&(state.auto===pendingAuto.value||Date.now()-pendingAuto.since>5000))pendingAuto=null;if(!pendingAuto)auto.checked=state.auto;status.textContent=(state.intervening?state.reminder+' ':'')+'距听讲位置 '+state.distance_from_home.toFixed(2)+' 米 · '+(state.intervening?'讲解暂停，等待归位':'小朋友'+state.label);}
      else status.textContent='小孩仿真未连接。请启动新版 Isaac Sim；断开时不会自动恢复讲解。';
      controls();window.handleChildAttention?.(state);
    }catch(e){available=false;badge.textContent='连接中断';controls();}
    setTimeout(poll,350);
  }
  controls();poll();
})();

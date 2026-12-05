/* Both writing surfaces share stroke data, including undo and clear. */
window.createHandwritingMirror=({isBusy,apply})=>{
  const source=crypto.randomUUID();let version=-1,generation=0;
  const mirror={
    payload(paths){return {paths,source};},
    ack(state){version=state.version;generation++;},
    async poll(){
      if(document.hidden||isBusy())return;
      const before=generation;
      try{
        const response=await fetch('/api/handwriting',{cache:'no-store'});
        if(!response.ok)throw Error('同步失败');
        const state=await response.json();
        if(before!==generation||isBusy()||state.version===version)return;
        const initial=version===-1;version=state.version;
        if(state.source===source||!Array.isArray(state.paths))return;
        apply(state.paths,state,initial);
      }catch{/* Keep current ink during a temporary connection failure. */}
    }
  };
  // Recursive polling prevents older responses overtaking newer ones.
  async function poll(){await mirror.poll();setTimeout(poll,200);}
  poll();return mirror;
};

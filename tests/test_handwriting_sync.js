/* Shared board polling must never replace unsent local strokes. */
const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
function surface(){
  let busy=false,resolve;const applied=[];
  const context={window:{},crypto:{randomUUID:()=> 'this-page'},document:{hidden:true},setTimeout(){},
    fetch:()=>new Promise(done=>{resolve=state=>done({ok:true,json:async()=>state});})};
  vm.runInNewContext(fs.readFileSync(require('node:path').join(__dirname,'../web/handwriting-sync.js'),'utf8'),context);
  const mirror=context.window.createHandwritingMirror({isBusy:()=>busy,apply:paths=>applied.push(paths)});
  context.document.hidden=false;
  return {mirror,applied,setBusy:value=>busy=value,reply:state=>resolve(state)};
}
test('receives shared strokes and remote clear, without republishing',async()=>{
 const s=surface(),paths=[{width:12,points:[[100,200],[200,300]]}];
 let poll=s.mirror.poll();s.reply({version:1,source:'other-page',paths});await poll;
 poll=s.mirror.poll();s.reply({version:2,source:'other-page',paths:[]});await poll;
 assert.deepEqual(s.applied,[paths,[]]);
});
test('a response arriving during local writing cannot erase local ink',async()=>{
 const s=surface(),poll=s.mirror.poll();s.setBusy(true);s.reply({version:1,paths:[]});await poll;
 assert.equal(s.applied.length,0);
});
test('old poll cannot overtake an acknowledged local publication',async()=>{
 const s=surface(),poll=s.mirror.poll();s.mirror.ack({version:2});s.reply({version:1,paths:[]});await poll;
 assert.equal(s.applied.length,0);
});
test('own publications do not reset the editable canvas',async()=>{
 const s=surface(),poll=s.mirror.poll();s.reply({version:1,source:s.mirror.payload([]).source,paths:[]});await poll;
 assert.equal(s.applied.length,0);
});

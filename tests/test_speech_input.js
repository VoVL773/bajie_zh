const test=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs');
const tick=()=>new Promise(resolve=>setImmediate(resolve));
function setup({permissionError=false,deferred=false}={}){
  const nodes=new Map(),recorders=[];let stopped=0,calls=0,resolveFetch;
  const el=id=>{if(!nodes.has(id))nodes.set(id,{value:'',maxLength:120,files:[],dataset:{},setAttribute(k,v){this[k]=v},click(){}});return nodes.get(id)};
  class Recorder{
    static isTypeSupported(){return true}
    constructor(){this.state='inactive';this.mimeType='audio/webm';recorders.push(this)}
    start(){this.state='recording'}
    stop(){this.state='inactive';queueMicrotask(()=>{this.ondataavailable({data:new Blob(['test'])});this.onstop()})}
  }
  class Reader{readAsDataURL(){this.result='data:audio/webm;base64,dGVzdA==';this.onload()}}
  const context={window:{MediaRecorder:Recorder,addEventListener(){}},document:{getElementById:el},navigator:{mediaDevices:{getUserMedia:async()=>{if(permissionError)throw {name:'NotAllowedError'};return {getTracks:()=>[{stop(){stopped++}}]}}}},MediaRecorder:Recorder,FileReader:Reader,AbortController,Blob,clearInterval,setInterval:()=>1,
    fetch:async()=>{calls++;const result={ok:true,json:async()=>({text:'我们来学汉字吧',model:'Whisper base',duration:2,elapsed:1})};if(deferred)return new Promise(resolve=>resolveFetch=()=>resolve(result));return result}};
  vm.runInNewContext(fs.readFileSync(require('node:path').join(__dirname,'../web/speech-input.js'),'utf8'),context);
  return {el,context,recorders,stopped:()=>stopped,calls:()=>calls,respond:()=>resolveFetch()};
}
test('record-stop transcribes to draft without sending and releases microphone',async()=>{
  const s=setup();await s.el('speechRecord').onclick();assert.equal(s.el('sendChild').disabled,true);
  await s.el('speechRecord').onclick();await tick();
  assert.equal(s.calls(),1);assert.equal(s.stopped(),1);assert.equal(s.el('childAnswer').value,'我们来学汉字吧');
  assert.equal(s.el('sendChild').disabled,false);assert.match(s.el('speechStatus').textContent,/点击 ↑ 发送/);
});
test('permission denial explains recovery and preserves draft',async()=>{
  const s=setup({permissionError:true});s.el('childAnswer').value='原输入';await s.el('speechRecord').onclick();
  assert.equal(s.calls(),0);assert.equal(s.el('childAnswer').value,'原输入');assert.match(s.el('speechStatus').textContent,/权限/);assert.equal(s.el('speechRecord').disabled,false);
});
test('new conversation discards late transcription',async()=>{
  const s=setup({deferred:true});await s.el('speechRecord').onclick();await s.el('speechRecord').onclick();await tick();
  s.context.window.cancelVoiceInput();s.respond();await tick();assert.equal(s.el('childAnswer').value,'');assert.equal(s.el('speechResult').hidden,true);
});
test('cancel during recording stops microphone without transcribing',async()=>{
  const s=setup();await s.el('speechRecord').onclick();s.context.window.cancelVoiceInput();await tick();
  assert.equal(s.calls(),0);assert.equal(s.stopped(),1);assert.equal(s.context.window.voiceInputBusy(),false);
});
test('uploaded audio appends to an existing draft and never submits',async()=>{
  const s=setup();s.el('childAnswer').value='你好';s.el('speechFile').files=[new Blob(['recording'])];s.el('speechFile').onchange();await tick();
  assert.equal(s.el('childAnswer').value,'你好 我们来学汉字吧');assert.equal(s.calls(),1);
});

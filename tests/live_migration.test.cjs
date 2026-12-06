const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
class Element {
 constructor(){this.children=[];this.value='';this.textContent='';this.dataset={};this.className='';this.classList={add(){},remove(){},toggle(){}};}
 append(...items){this.children.push(...items);}
 replaceChildren(...items){this.children=items;}
 set innerHTML(v){this.children=[];}
 get scrollHeight(){return this.children.length;}
 querySelector(){return null;}
 setAttribute(){}
 play(){return Promise.resolve();}
 pause(){}
}
function fixture(t){
 const elements=new Map(), sent=[],requests=[];
 const $=id=>{if(!elements.has(id))elements.set(id,new Element());return elements.get(id);};
 $('scenario').value='failed_payment_arrangement';$('callDirection').value='outbound';
 const track={enabled:true,stop(){this.stopped=true;}};
 const stream={getTracks:()=>[track],getAudioTracks:()=>[track]};
 let ctx;
 class Peer {
  constructor(){this.iceGatheringState='complete';this.connectionState='new';}
  addTrack(){}
  createDataChannel(){return this.channel={readyState:'open',send:event=>{
   const msg=JSON.parse(event);sent.push(msg);
   if(msg.type==='session.close')queueMicrotask(()=>{
    ctx.events({type:'session.input_transcript.delta',event_id:'final',delta:' Goodbye.',start_ms:1000,end_ms:1400});
    ctx.events({type:'session.closed',reason:'close_requested'});
   });
  },close(){this.readyState='closed';}};}
  async createOffer(){return {type:'offer',sdp:'v=0 fake offer'};}
  async setLocalDescription(d){this.localDescription=d;}
  async setRemoteDescription(d){this.remoteDescription=d;ctx.events({type:'session.started'});}
  close(){this.connectionState='closed';}
 }
 ctx=vm.createContext({document:{getElementById:$,createElement:()=>new Element()},
  console:{log(){}},window:{},navigator:{mediaDevices:{getUserMedia:async()=>stream}},
  RTCPeerConnection:Peer,AbortController,setTimeout,clearTimeout,setInterval:()=>1,clearInterval(){},
  fetch:async(url,opts)=>{
   if(url!='/api/session')return new Promise(()=>{});
   requests.push({url,...JSON.parse(opts.body)});
   return {ok:true,json:async()=>({sdp:'v=0 fake answer',session_id:'live_mock',model:'gpt-live-1',variation:{communication:'quiet',difficulty:'medium'},scenario:{id:'failed_payment_arrangement',name:'Rachel',consumer_name:'Rachel Carter'}})};
  }});
 vm.runInContext(fs.readFileSync('static/app.js','utf8'),ctx);
 t.after(()=>ctx.end());
 return {ctx,$,sent,requests,track,run:code=>vm.runInContext(code,ctx)};
}
test('outbound connects through backend Live SDP; greeting and mute work',async t=>{
 const a=fixture(t);await a.ctx.start();assert.equal(a.requests.length,0);assert.equal(a.track.enabled,false);
 await a.ctx.connectCall(a.run('activeCallId'));
 assert.equal(a.requests[0].sdp,'v=0 fake offer');
 assert.equal(a.run('callPhase'),'live');assert.equal(a.track.enabled,true);
 assert.equal(a.sent[0].type,'session.commentary.append');
 a.ctx.mute();assert.equal(a.track.enabled,false);a.ctx.mute();assert.equal(a.track.enabled,true);
});
test('inbound waits for answer; canceled ringing never creates session',async t=>{
 const a=fixture(t);a.$('callDirection').value='inbound';await a.ctx.start();
 assert.equal(a.run('callPhase'),'ringing');assert.equal(a.requests.length,0);
 const id=a.run('activeCallId');a.ctx.end();await a.ctx.connectCall(id);assert.equal(a.requests.length,0);
});
test('late microphone permission after cancel stops tracks',async t=>{
 const a=fixture(t);let resolve;
 a.ctx.navigator.mediaDevices.getUserMedia=()=>new Promise(r=>{resolve=r;});
 const starting=a.ctx.start();a.ctx.end();resolve({getTracks:()=>[a.track]});await starting;
 assert.equal(a.track.stopped,true);assert.equal(a.requests.length,0);
});
test('interleaved transcript fragments retain speaker/timing and deduplicate events',t=>{
 const a=fixture(t);
 for(const e of [
 {type:'session.input_transcript.delta',event_id:'a',delta:'Hello',start_ms:100,end_ms:200},
 {type:'session.output_transcript.delta',event_id:'b',delta:'Hi',start_ms:150,end_ms:230},
 {type:'session.input_transcript.delta',event_id:'c',delta:' Rachel',start_ms:210,end_ms:350},
 {type:'session.input_transcript.delta',event_id:'c',delta:' Rachel',start_ms:210,end_ms:350},
 ])a.ctx.events(e);
 assert.equal(a.run('evaluationTurns.length'),2);
 assert.equal(a.run('evaluationTurns[0].text'),'Hello Rachel');
 a.$('clearTranscript').onclick();
 a.ctx.events({type:'session.output_transcript.delta',event_id:'d',delta:' again',start_ms:400,end_ms:500});
 assert.equal(a.run('evaluationTurns[1].text'),'Hi again');
 assert.equal(a.$('transcript').children.length,1);
});
test('End call waits for session.closed and includes final transcript in evaluation',async t=>{
 const a=fixture(t);await a.ctx.start();await a.ctx.connectCall(a.run('activeCallId'));
 a.ctx.events({type:'session.input_transcript.delta',event_id:'initial',delta:'Thanks.',start_ms:100,end_ms:300});
 await a.ctx.finishAndPrepareResults();
 assert.equal(a.run('finalizedCall.transcript_quality.finalization_confirmed'),true);
 assert.match(a.run('finalizedCall.turns[0].text'),/Goodbye/);
 assert.equal(a.run('finalizedCall.scenario_id'),'failed_payment_arrangement');
 assert.equal(a.run('evaluationBusy'),false);assert.equal(a.track.stopped,true);
});
test('fictional payment details and consent remain visible after Clear',t=>{
 const a=fixture(t);
 a.ctx.events({type:'session.input_transcript.delta',event_id:'card-request',delta:'What is your debit card number?',start_ms:100,end_ms:200});
 a.$('clearTranscript').onclick();
 a.ctx.events({type:'session.output_transcript.delta',event_id:'card-part',delta:'4117 8272 9473 6624. Expiration 12/30, code 872. Yes, I agree to pay $200 Friday.',start_ms:300,end_ms:400});
 assert.match(a.run('JSON.stringify(evaluationTurns)'),/4117 8272 9473 6624/);
 assert.match(a.run('JSON.stringify(evaluationTurns)'),/agree to pay \$200 Friday/);
 assert.match(JSON.stringify(a.$('transcript').children),/4117 8272 9473 6624/);
 assert.match(JSON.stringify(a.$('transcript').children),/code 872/);
 assert.equal(a.$('transcript').children.length,1);
});
test('evaluation display includes outcome, alternative wording and targeted training',t=>{
 const a=fixture(t);
 a.ctx.renderResults({outcome:{status:'meaningful_follow_up',reason:'Callback Friday',evidence:[]},
  mistakes:[{issue:'No payment date',alternative:'What date works?',evidence:[{turn_id:'turn-1',quote:'Later'}]}],
  missed_opportunities:[],training_recommendations:[{area:'Closing',practice:'Practice an amount and date recap',evidence:[]}]});
 const rendered=JSON.stringify(a.$('resultsContent').children);
 for(const text of ['meaningful follow up','What date works?','Practice an amount and date recap']) assert.ok(rendered.includes(text));
});

test('compliance display shows each required disclosure component',t=>{
 const a=fixture(t);
 a.ctx.renderResults({compliance:{mini_miranda:{status:'fail',reason:'Missing information use.',evidence:[],components:{information_use:{status:'fail',reason:'Information-use clause missing.',evidence:[]}}}}});
 const rendered=JSON.stringify(a.$('resultsContent').children);
 assert.ok(rendered.includes('mini miranda / information use'));
 assert.ok(rendered.includes('Information-use clause missing.'));
});

test('Taylor and Jordan can request evaluation after ending a call',async t=>{
 for (const scenarioId of ['account_explanation','needs_more_time']) {
  const a=fixture(t);await a.ctx.start();await a.ctx.connectCall(a.run('activeCallId'));
  a.run(`activeScenarioId = ${JSON.stringify(scenarioId)}`);
  const removed=[];
  a.$('seeResultsBtn').classList.remove=value=>removed.push(value);
  await a.ctx.finishAndPrepareResults();
  assert.equal(a.run('finalizedCall.scenario_id'),scenarioId);
  assert.ok(removed.includes('hidden'));
  assert.equal(a.run('evaluationBusy'),false);
  assert.doesNotMatch(a.$('resultsHint').textContent,/only for Rachel/);
 }
});
test('collector preview formats charge-off amount and payment history',t=>{
 const a=fixture(t);
 assert.equal(a.ctx.displayValue('charge_off_amount',2034.62),'$2,034.62');
 assert.equal(a.ctx.displayValue('payment_history',[{date:'2026-02-21',amount:226.06,status:'Completed'}]),'2026-02-21 — $226.06 — Completed');
 assert.equal(a.ctx.displayValue('payment_history',[]),'No payments recorded');
});
test('name prompt validates input, shows loading dots, and personalises score sends the reference name to evaluator',async t=>{
 const a=fixture(t);a.run('finalizedCall={turns:[{speaker:"agent",text:"Hello"}]}');
 const answers=['   ',' Adi '];let prompts=0,resolve,body;
 a.ctx.window.prompt=()=>{prompts++;return answers.shift();};
 a.ctx.fetch=async(url,options)=>{assert.equal(url,'/api/evaluate');body=JSON.parse(options.body);return new Promise(r=>resolve=r);};
 const pending=a.ctx.seeResults();
 assert.equal(prompts,2);assert.equal(a.run('evaluationBusy'),true);
 assert.equal(a.$('resultsContent').children[0].children[1].children.length,3);
 assert.equal(a.$('resultsContent').children[0].children[1].className,'evaluationDots');
 await a.ctx.seeResults();assert.equal(prompts,2);
 assert.deepEqual(body,{turns:[{speaker:'agent',text:'Hello'}],collector_name:'Adi'});
 resolve({ok:true,json:async()=>({grading:{score:85,grade:'B',result:'pass',colour:'green',sections:{}},compliance:{},performance:{}})});
 await pending;
 assert.equal(a.$('evaluationHeading').textContent,'Here are your results, Adi.');
 assert.match(JSON.stringify(a.$('resultsContent')),/85 \/ 100/);
 assert.match(JSON.stringify(a.$('resultsContent')),/gradeCard--green/);
 assert.equal(a.run('evaluationBusy'),false);
 assert.equal(a.$('seeResultsBtn').disabled,false);
});
test('cancelling name dialog never starts evaluation',async t=>{
 const a=fixture(t);a.run('finalizedCall={turns:[{speaker:"agent",text:"Hello"}]}');
 a.ctx.window.prompt=()=>null;
 a.ctx.fetch=()=>{throw Error('Must not request evaluation');};
 await a.ctx.seeResults();assert.equal(a.run('evaluationBusy'),false);
});

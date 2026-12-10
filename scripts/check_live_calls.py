"""Interactive audio checks of the current Live prompt. JSON commands on stdin.
Uses macOS speech synthesis for collector audio, not browser/microphone input.
Saves actual provider captions and source hashes; does not alter application code.
Run: python scripts/check_live_calls.py
Commands: {"command":"start","label":"inbound_good","direction":"inbound"},
{"command":"say","label":"inbound_good","text":"..."}, {"command":"finish","label":"inbound_good"}
"""
import ast
import base64
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import websocket
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scenario_loader import load_scenarios
load_dotenv(ROOT/'.env')
KEY = os.getenv('OPENAI_API_KEY','').strip()
MODEL = os.getenv('OPENAI_LIVE_MODEL','gpt-live-1.1').strip()
SOURCE = (ROOT/'app.py').read_text()
TREE = ast.parse(SOURCE)
BUILDER = next(n for n in TREE.body if isinstance(n,ast.FunctionDef) and n.name=='build_live_instructions')
NS={'json':json}
exec(compile(ast.Module(body=[BUILDER],type_ignores=[]),'app.py','exec'),NS)
SCENARIO=next(s for s in load_scenarios() if s['id']=='failed_payment_arrangement')
# Read the actual startup payload from the handler, replacing only WebRTC transport.
HANDLER=next(n for n in TREE.body if isinstance(n,ast.AsyncFunctionDef) and n.name=='create_live_session')
PAYLOAD=next(n for n in ast.walk(HANDLER) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='payload' for t in n.targets))
SESSION_AST=next(v for k,v in zip(PAYLOAD.value.keys,PAYLOAD.value.values) if isinstance(k,ast.Constant) and k.value=='session')
STAMP=datetime.now(ZoneInfo('America/New_York')).strftime('%Y%m%d_%H%M%S')
DEST=ROOT/'reports'/f'live_calls_{STAMP}'
DEST.mkdir(parents=True,exist_ok=True)
LOCK=threading.Lock()
def emit(value):
    with LOCK: print(json.dumps(value),flush=True)

class Call:
    def __init__(self,label,direction,scenario=None):
        if direction not in ('inbound','outbound') or not label.replace('_','').isalnum(): raise ValueError('Invalid label/direction')
        self.label=label; self.direction=direction; self.events=[]; self.sent=[]; self.session=None
        self.started=threading.Event(); self.closed=threading.Event(); self.stop=threading.Event()
        self.audio=queue.Queue(); self.last_caption=0; self.last_speech=0; self.errors=[]; self.t0=time.monotonic()
        self.scenario = scenario or SCENARIO
        instructions=NS['build_live_instructions'](self.scenario,direction)
        self.config=eval(compile(ast.Expression(SESSION_AST),'app.py','eval'),{'LIVE_MODEL':MODEL,'live_instructions':instructions,'scenario':self.scenario})
        self.config['audio']['format']={'type':'audio/pcm','rate':24000}
        self.info={'label':label,'direction':direction,'scenario_name':self.scenario['consumer']['name'],'requested_model':MODEL,
          'method':'Continuous Live WebSocket audio; collector lines synthesized with macOS Samantha. Actual provider captions. No browser/ringing test.',
          'source_sha256':{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in ('app.py','scenario_loader.py','static/app.js', *(str(path.relative_to(ROOT)) for path in sorted((ROOT/'scenarios').glob('*.json'))))},
          'instructions_sha256':hashlib.sha256(instructions.encode()).hexdigest(),'created_local':datetime.now(ZoneInfo('America/New_York')).isoformat()}
        (DEST/f'{label}.instructions.txt').write_text(instructions)
        self.ws=websocket.create_connection('wss://api.openai.com/v1/live/sessions',header=[f'Authorization: Bearer {KEY}'],suppress_origin=True,timeout=30)
        threading.Thread(target=self.receive,daemon=True).start()
        self.send({'type':'session.start','session':self.config})
        if not self.started.wait(30): raise RuntimeError('No session.started: '+str(self.errors))
        threading.Thread(target=self.feed,daemon=True).start()
        # Match the frontend's duplicate greeting commentary as well as startup input.
        self.send({'type':'session.commentary.append','delegation_id':None,'content':self.config['input'][0]['content'][0]['text']})
        timer=threading.Timer(720,self.finish);timer.daemon=True;timer.start()
    def send(self,event): self.ws.send(json.dumps(event))
    def receive(self):
        try:
            while not self.stop.is_set():
                raw=self.ws.recv()
                if not raw: break
                event=json.loads(raw); kind=event.get('type','')
                if kind=='session.output_audio.delta':
                    import numpy as np
                    samples=np.frombuffer(base64.b64decode(event['delta']),dtype='<i2').astype(float)
                    if samples.size and np.sqrt(np.mean(samples*samples))>150: self.last_speech=time.monotonic()
                    continue
                self.events.append(event)
                if kind=='session.started': self.session=event.get('session');self.started.set()
                if kind=='session.output_transcript.delta': self.last_caption=time.monotonic()
                if kind=='error': self.errors.append(event);emit({'label':self.label,'error':event})
                if kind=='session.closed': self.closed.set();break
        except Exception as exc:
            if not self.stop.is_set(): self.errors.append(str(exc))
        finally: self.save()
    def feed(self):
        target=time.monotonic()
        while not self.stop.is_set() and not self.closed.is_set():
            try: chunk=self.audio.get_nowait()
            except queue.Empty: chunk=bytes(4800)
            try: self.send({'type':'session.input_audio.append','audio':base64.b64encode(chunk).decode()})
            except Exception: break
            target+=0.1;time.sleep(max(0,target-time.monotonic()))
    def collect(self,offset,timeout=60):
        begin=time.monotonic()
        while time.monotonic()-begin<timeout:
            time.sleep(.15)
            replies=[e.get('delta','') for e in self.events[offset:] if e.get('type')=='session.output_transcript.delta']
            if replies and self.audio.empty() and time.monotonic()-max(self.last_caption,self.last_speech)>2.5: break
            if self.closed.is_set() or self.errors: break
        self.save()
        return {'label':self.label,'consumer':''.join(e.get('delta','') for e in self.events[offset:] if e.get('type')=='session.output_transcript.delta'),
                'collector_heard':''.join(e.get('delta','') for e in self.events[offset:] if e.get('type')=='session.input_transcript.delta'), 'errors':self.errors}
    def say(self,text):
        with tempfile.TemporaryDirectory(prefix='orion-live-speech-') as temp:
            aiff=Path(temp)/'speech.aiff';pcm=Path(temp)/'speech.pcm'
            subprocess.run(['say','-v','Samantha','-r','175','-o',str(aiff),text],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            subprocess.run(['ffmpeg','-v','error','-y','-i',str(aiff),'-ar','24000','-ac','1','-f','s16le',str(pcm)],check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
            data=pcm.read_bytes()
        offset=len(self.events)
        self.sent.append({'text':text,'wall_seconds':round(time.monotonic()-self.t0,2)})
        for i in range(0,len(data),4800): self.audio.put(data[i:i+4800].ljust(4800,b'\0'))
        return self.collect(offset, max(60,len(data)/48000+40))
    def save(self):
        report={**self.info,'resolved_session':self.session,'closed':self.closed.is_set(),'collector_source_lines':self.sent,'events':self.events,'errors':self.errors}
        (DEST/f'{self.label}.json').write_text(json.dumps(report,indent=2)+'\n')
        turns=[]
        for event in self.events:
            kind=event.get('type')
            if kind not in ('session.input_transcript.delta','session.output_transcript.delta'):continue
            who='Collector' if kind=='session.input_transcript.delta' else self.scenario['consumer']['name']
            start=event.get('start_ms',0);end=event.get('end_ms',start)
            if turns and turns[-1]['speaker']==who and start-turns[-1]['end']<1800:
                turns[-1]['text']+=event['delta'];turns[-1]['end']=end
            else: turns.append({'speaker':who,'text':event['delta'],'start':start,'end':end})
        lines=[f'# {self.label.replace("_"," ").title()}', '',self.info['method'],'',f'Model: {MODEL}; direction: {self.direction}.','',
          'AI replies below are actual Live captions, not scripted answers. Collector text is the provider transcription of synthesized speech. Only fictional card data is used.','']
        for turn in turns: lines += [f'**{turn["speaker"]} ({turn["start"]/1000:.1f}s):** {turn["text"].strip()}','']
        (DEST/f'{self.label}.md').write_text('\n'.join(lines))
    def finish(self):
        if self.stop.is_set():return
        try: self.send({'type':'session.close'});self.closed.wait(15)
        finally: self.stop.set();self.ws.close();self.save()
        return {'label':self.label,'closed':self.closed.is_set(),'file':str(DEST/f'{self.label}.md')}

calls={}
pool=concurrent.futures.ThreadPoolExecutor(max_workers=4)
def execute(cmd):
    label=cmd.get('label')
    try:
        if cmd['command']=='start':
            call=Call(label,cmd['direction']);calls[label]=call;result=call.collect(0,30)
        elif cmd['command']=='say': result=calls[label].say(cmd['text'])
        elif cmd['command']=='finish':result=calls[label].finish()
        else:raise ValueError('Unknown command')
        emit(result)
    except Exception as exc:emit({'label':label,'error':str(exc).replace(KEY,'[key]') if KEY else str(exc)})

if __name__=='__main__':
    if not KEY:raise SystemExit('OPENAI_API_KEY missing')
    emit({'ready':True,'reports':str(DEST),'model':MODEL})
    try:
        for line in sys.stdin:
            if line.strip():pool.submit(execute,json.loads(line))
    finally:
        pool.shutdown(wait=True)
        for call in calls.values():call.finish()

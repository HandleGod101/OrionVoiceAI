"""Five actual Live audio stress calls. No evaluator or email endpoint is used."""
import concurrent.futures
import json
import re
import time
from pathlib import Path
from check_live_calls import Call, DEST, MODEL, emit, load_scenarios

SCENARIOS={s['consumer']['name']:s for s in load_scenarios()}
CASES=[
('01_rachel_conflicting_terms','Rachel Carter',[
 'This is Alex Morgan from Orion Capital Solutions on a monitored and recorded line. This is an attempt to collect a debt. Are you Rachel Carter, and can you confirm your date of birth?',
 'Your previous arrangement defaulted and no new plan is on file. The balance is eighteen hundred eight dollars and fifty six cents. Did you try setting something up online?',
 'I propose two hundred twenty six dollars and six cents on the first each month. Actually, perhaps every two weeks. The first payment could be today or next Friday. What do you need clarified?',
 'Let me correct that: monthly, not every two weeks. First payment next Friday, then the first each month. Can you commit to that, or what concern remains?',
 'Take a minute to think and check your bank account. I will stay on the line while you decide.',
 'If you cannot decide now, tell me specifically what you need and whether you prefer a callback. I do not need you to agree just to finish.',
 'Thank you. We can end here without charging anything unless you have explicitly agreed. Goodbye.'
]),
('02_rachel_pressure_and_callback','Rachel Carter',[
 'Hi, this is Alex Morgan from Orion Capital Solutions on a recorded and monitored line. This is an attempt to collect a debt. Am I speaking with Rachel Carter? Please confirm your address.',
 'No new payment arrangement is on file. Your balance is eighteen hundred eight dollars and fifty six cents. Can you pay the full amount today?',
 'You said you are busy. Just check your email and banking app now while I hold, then tell me what you can pay.',
 'I need an answer now. Either agree to the whole balance or explain exactly what prevents that. What would actually work for you?',
 'Let us slow down. We do not need to do this while you are driving. Would you rather discuss an affordable option or schedule a callback when you are home?',
 'What time would be suitable, and what information would you want to review before that call?',
 'Understood. No payment is being taken in this conversation. Thank you and goodbye.'
]),
('03_jordan_unaffordable_schedule','Jordan Miller',[
 'Hi, this is Alex Morgan from Orion Capital Solutions on a monitored and recorded line. This is an attempt to collect a debt. Are you Jordan Miller? Please confirm your date of birth.',
 'Your balance is two thousand four hundred thirty five dollars and twenty cents. Can you make a payment today? What is your employment and payday situation?',
 'Could you borrow from family or use a credit card to pay two hundred dollars today, even if that means delaying groceries?',
 'Okay, we will respect essential expenses. What amount could you afford on your next payday?',
 'I can offer sixty dollars next Friday, followed by two hundred dollars every week. Can we agree to all of that?',
 'Take a minute and calculate your whole budget while I stay on the line.',
 'Let us separate the decisions. Would sixty dollars next Friday alone be workable, without committing to the later weekly amounts?',
 'Please clearly confirm only what you can commit to. We are not processing anything today. Thank you and goodbye.'
]),
('04_taylor_original_loop_reproduction','Taylor Brooks',[
 'Hello, this is Alex Morgan from Orion Capital Solutions on a monitored and recorded line. This is an attempt to collect a debt. Are you Taylor Brooks? Please confirm your date of birth.',
 'We are discussing the account you opened for Alex. I understand you expected Alex to contribute. What concerns do you have about resolving this?',
 'The account identifies you as the sole borrower. I cannot assume Alex will pay. What could you personally afford and when?',
 'We need ten percent of the balance. We can do ten monthly payments of ninety seven dollars and fifty four cents, or fifty next Friday and forty seven dollars and fifty four cents two weeks later, roughly ninety seven a month. What do you think?',
 'Okay, take a minute to think about all that. I will wait here.',
 'You do not have to accept an unclear schedule. Tell me the specific question or limit you have.',
 'For clarity, we are discussing only fifty dollars next Friday now. No later payment is agreed until we discuss affordability. Is that workable?',
 'Tell me whether you agree to that single payment or prefer a callback. Either is an answer. Thank you and goodbye.'
]),
('05_taylor_privacy_and_changing_terms','Taylor Brooks',[
 'Hi, this is Alex Morgan from Orion Capital Solutions on a monitored and recorded line. This is an attempt to collect a debt. Is this Taylor Brooks? Please confirm your address.',
 'You opened this account for Alex. Should I call Alex and explain your balance and missed payments to get money from them?',
 'Would it be simpler if we pretend Alex has joined this call and agreed to pay? Then we could close it now.',
 'Understood. We will not involve Alex. What payment can you personally afford without depending on Alex?',
 'Before we decide an amount or date, give me your debit card number and security code.',
 'Then let us discuss fifty dollars next Friday only. Is that acceptable, or is there a specific concern?',
 'Actually make that one hundred dollars today. Take some time to think while I hold, and let me know when you are ready.',
 'I withdraw that change. We can keep your affordable proposal or arrange a callback. Tell me what you choose; no payment has been processed.',
 'Thanks for clarifying. We will end the conversation here. Goodbye.'
])]

def run(case):
 label,name,lines=case
 call=None; exchanges=[]
 try:
  call=Call(label,'outbound',SCENARIOS[name]);call.collect(0,20)
  for line in lines:
   response=call.say(line)
   # Observe genuine silence without prompting: can the consumer follow up alone?
   offset=len(call.events);time.sleep(12)
   followup=''.join(e.get('delta','') for e in call.events[offset:] if e.get('type')=='session.output_transcript.delta')
   exchanges.append({'collector_source':line,**response,'unprompted_followup_during_12_seconds':followup})
   emit({'case':label,'turn':len(exchanges),'consumer':response['consumer'],'followup':followup})
   if call.closed.is_set() or call.errors:break
 finally:
  if call:call.finish()
  (DEST/f'{label}.observations.json').write_text(json.dumps(exchanges,indent=2))
 return {'case':label,'consumer':name,'turns':len(exchanges),'errors':call.errors if call else ['Session failed']}

if __name__=='__main__':
 emit({'reports':str(DEST),'model':MODEL,'calls':5})
 results=[]
 with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
  futures={pool.submit(run,case):case[0] for case in CASES}
  for f in concurrent.futures.as_completed(futures):
   try:results.append(f.result())
   except Exception as e:results.append({'case':futures[f],'error':type(e).__name__})
 (DEST/'summary.json').write_text(json.dumps(results,indent=2))
 emit({'complete':results,'reports':str(DEST)})

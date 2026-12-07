# Orion Voice Trainer V2

## New in V2
- JSON scenario library (`scenarios/`, one file per character)
- collector-facing brief separated from hidden AI context
- communication: quiet / talkative / impatient / confused
- difficulty: easy / medium / hard
- every dimension supports Random
- repeated runs of the same base scenario can therefore behave differently
- no grading/scoring

## Run

Enter environment:
```bash
conda activate voicebot
```
Then:
```bash
 ./run_mac.sh  
```

If needed
```bash
lsof -ti :8000 | xargs kill -9
```


To share
```bash
python -m uvicorn app:app --host 127.0.0.1 --port 8000

In new terminal run share_mac.sh
copy link
```


If installing on new computer:

```bash
python -m pip install -r requirements.txt

Copy `.env.example` to `.env`, add your key, then:

python -m uvicorn app:app --host 127.0.0.1 --port 8000 --reload & open http://127.0.0.1:8000

or  ./run_mac.sh  / ./run_windows.bat

```





## Adding your 100 scenarios

Edit the character’s file in `scenarios/`:

```text
scenarios/
├── 01_rachel_carter.json
├── 02_jordan_miller.json
└── 03_taylor_brooks.json
```

Each file contains one scenario object (no surrounding array). The numeric prefixes preserve dropdown order. To add a scenario, copy a file as `04_new_character.json` and assign a unique `id`. Existing IDs remain unchanged so calls and evaluation continue to use the same scenarios. Files are reread on each request; start a new call to use updated instructions.

```json
{
  "id": "fictional_name",
  "name": "New Scenario",
  "description": "Admin-facing description.",
  "collector_brief": "Only what the trainee should know before the call.",
  "consumer": {"name": "Fictional Name"},
  "account": {
    "account_id": "TRAIN-AB-123456",
    "balance": 1000,
    "status": "No active arrangement."
  },
  "mock_payment_card": {
    "number": "0000 0000 0000 0000",
    "expiration": "12/30",
    "security_code": "000",
    "training_only": true
  },
  "situation": {
    "reason_for_call": "Why they called.",
    "consumer_belief": "What they think happened.",
    "actual_state": "What actually happened."
  },
  "hidden_facts": [
    "AI-only fact that should emerge naturally."
  ]
}
```

The scenario picker shows a fictional collector-facing account preview with the available consumer profile, account details, and payment history. `/api/scenarios` sends only `consumer`, `account`, and `collector_brief` for that preview; AI-only `mock_payment_card`, `situation`, `hidden_facts`, behavior rules, and voice style stay server-side. If a scenario uses `mock_payment_card`, use deliberately invalid training placeholders only.

Use fictional/anonymized training information; don't paste real consumer PII into the scenario library.


## Default voice engine: GPT-Live

The main page uses GPT-Live with a concise consumer prompt. Start the app normally and open `/`; scenario controls, inbound/outbound ringing, mute, transcript Copy/Clear, and Rachel's post-call evaluation remain available.

`OPENAI_LIVE_MODEL` defaults to `gpt-live-1`. `/api/session` and `/api/live/session` both accept the Live SDP request. The legacy Realtime endpoint and prompt have been removed from `app.py`. The legacy conversation-check script reads its prompt from `app_old.py`.

The server exchanges SDP with OpenAI; the API key stays on the server. Live transcript fragments are grouped by speaker and session timestamps for display and evaluation. End call requests graceful Live shutdown and waits up to 15 seconds for final transcripts; unconfirmed shutdown is flagged as incomplete. Clear hides the visible transcript but retains the current call's evaluation evidence until a new call or refresh.

The obsolete `/live-test` page route has been removed. No evaluation model or rubric was changed by the voice migration.

## Collection evaluation

Rachel's post-call evaluation separates compliance, collection effectiveness, and coaching. It checks account accuracy against the server's scenario account, reasonable urgency, payment attempts, amount/date, objection handling, negotiation, closing, and finalization. Outcome is separate from effort: a genuine refusal can follow a strong collection attempt. Feedback includes evidenced mistakes, suggested alternative wording, missed opportunities, and training exercises.

Configure Rachel's server-side `evaluation_policy.approved_payment_process` in `scenarios/01_rachel_carter.json`; it defaults to `null` pending management input. Contact permission accepts Makayla's question: “Is this the best number to reach you Monday through Friday, 9 AM to 6 PM, and leave a message if needed?” Equivalent reachability questions, “weekdays,” and “9 to 6” in this business-hours context are accepted. The question must cover contact/reachability, days, hours, and leaving a message. Missing elements or an explicitly different window fail when clearly transcribed. The question itself makes the check applicable; a separate callback proposal is not required. When no contact permission or collector callback is discussed, it remains not applicable. There are no client-specific exceptions. These are internal training requirements, not a statement of universal law. Add `account.original_creditor` when known; do not guess it from `rights_holder`. Unknown facts/processes cannot support definitive failures. A transcript cannot verify technical payment security or actual processing.

Mini-Miranda uses one presence check: pass when the collector states the debt-collection disclosure or a clear equivalent, fail otherwise. “This is an attempt to collect a debt” is sufficient; all three clauses and exact wording are not required. A pass still requires a real collector quote. The result reflects the captured transcript, which can omit speech.

Identity verification tracks the consumer's actual answer and its ordering relative to the first protected collector disclosure. Name-only confirmation or an unanswered question cannot pass. Orion’s approved rule is full name plus either date of birth or address, completed before disclosure. Rachel’s `evaluation_policy.identity_verification` uses `{"require_name": true, "any_of_fields": ["date_of_birth", "address"]}`. Either additional identifier is sufficient; both are not required. The full name may be supplied by the consumer or explicitly confirmed when the collector states it. First name alone is insufficient. Ambiguous ordering, missing transcript sections, or identity values that cannot be confidently matched also require review. The evaluator receives scenario identity reference fields to check responses, alongside account facts.

The full fictional training conversation, including spoken mock card details, is visible in the transcript and copied text and sent unchanged to the evaluator. No payment masking is applied. Use fictional payment details only; real card data would also be displayed and sent. No new transcript persistence is added.

Offline checks: `python3 -m unittest discover -s tests -p 'test_*.py'` and `node --test tests/live_migration.test.cjs`. These verify request contracts, evidence validation, policy handling, complete payment transcripts, and rendering; they do not establish model grading accuracy. Validate the rubric with representative good, bad, and mixed calls before relying on scores.

### Evaluation scorecard

See results asks for a name in the browser's native prompt before starting evaluation. Cancel stops the request; a blank name is rejected. Animated dots indicate loading. The results heading includes the entered name, which is sent to the evaluator as a name reference. A matching or similar spoken collector introduction is still required; entering the name alone does not earn points.

Compliance contributes 40% and collection performance 60%. Grades: A (90%+, blue), B (80%+, green), C (70%+, yellow), D (60%+, orange), F (below 60%, red). Only a confirmed omitted Mini-Miranda automatically fails the call regardless of score. Other failed checks lose their points. Not-applicable and needs-review checks retain their labels but earn zero points; all criteria remain in the 100-point denominator so every completed evaluation receives a score. Identity verification requires consumer full-name confirmation plus a supplied DOB or address, without checking disclosure timing.

### Email evaluation reports

Every successful evaluation attempts to email the entered collector name, full transcript, score/grade, and formatted evaluation feedback to **oriontest48@gmail.com**. Emails include an HTML scorecard, readable criteria and coaching sections, and speaker-labelled transcript, with a plain-text alternative. The recipient is fixed on the server. The page shows whether SMTP accepted the message, configuration is missing, or sending failed. SMTP acceptance does not guarantee inbox delivery; check spam as well. Each new evaluation request sends a new report.

Set SMTP_HOST, SMTP_PORT (587 for STARTTLS or 465 for TLS), SMTP_FROM, SMTP_USERNAME, and SMTP_PASSWORD in your local .env, then restart the server. Use credentials supplied for SMTP by your email provider. Do not commit credentials or enter them in chat. No additional Python dependency is required. Without these settings, evaluations still work but emails are not sent. Email errors do not discard results. Reports include the full training transcript, including spoken fictional payment details.

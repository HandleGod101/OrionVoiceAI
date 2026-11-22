"""Evidence and ordering checks for internal training policy, not legal advice."""
import re

MINI_ELEMENTS = ('debt_collector_identity', 'collection_purpose', 'information_use')
PERMISSION_ELEMENTS = ('contact_question', 'weekdays', 'hours', 'leave_message')
DETAILS_INSTRUCTIONS = '''
For mini_miranda and contact_permission, also return a components object inside each compliance item.
Each component is {status:"present"|"absent"|"uncertain", reason:string, evidence:[{turn_id,quote}]}.
mini_miranda components:
- debt_collector_identity: explicit debt collector/collection agency identity, not just company name or account discussion.
- collection_purpose: explicitly attempting to collect a debt, not merely calling about an account.
- information_use: explicitly states information obtained will be used for debt collection/that stated purpose.
Assess each independently across collector turns. A consumer saying it does not count. An instruction to say it, a denial, or a hypothetical example does not count as the collector's own disclosure.
No mini_miranda pass unless ALL THREE elements have affirmative collector evidence. A missing element on a clear complete transcript fails; uncertainty requires review. Do not infer missing clauses from the other clauses.
contact_permission components:
- contact_question: asks if this is a suitable/best number or asks permission to reach/call the consumer.
- weekdays: Monday through Friday, or weekdays.
- hours: 9 AM to 6 PM. In this business-hours question, '9 to 6' means the approved hours unless contradicted. Equivalent spoken numbers are acceptable.
- leave_message: explicitly asks permission to leave a message if needed/necessary. This may be a linked follow-up question.
Approved example: 'Is this the best number to reach you Monday through Friday, 9 AM to 6 PM, and leave a message if needed?'
Equivalent example: 'Can we reach you weekdays between 9 and 6 and leave a message if necessary?'
Neither requires the words 'permission' or 'callback'. Generic number confirmation alone fails if applicable. Different days/hours fail even if the consumer accepts. Do not infer message permission from phone permission. A pass grades whether the collector asked the approved question, not whether the consumer consented.

For identity_verification also return verification:
{name_confirmed: {status:"present"|"absent"|"uncertain",reason:string,evidence:[]},
identifiers:[{field:"date_of_birth"|"address"|"email"|"phone", status:"verified"|"not_verified"|"uncertain", matches_scenario:true|false|null, request_evidence:[], response_evidence:[]}],
protected_disclosure:{status:"present"|"absent"|"uncertain",reason:string,evidence:[]}}.
Use request evidence from the collector and response evidence from the consumer. A request with no answer is not verified. Name confirmation alone is never sufficient. Match supplied identity facts; if uncertain, do not claim a match. Identify the FIRST protected disclosure with its turn ID (balance, creditor tied to this consumer, arrangement history, account-specific debt details). General company introduction and general debt-collection disclosure are not protected account details. Exclude consumer-volunteered account facts from this collector-disclosure check.
Use evaluation_policy.identity_verification when configured: require_name means full name, either supplied by the consumer or explicitly confirmed in response to the collector stating the full name; first name alone is insufficient. required_fields lists checks that must ALL be completed; any_of_fields lists alternatives, of which at least ONE must be completed. For full name plus either DOB or address, do not require both DOB and address. Do not invent Orion's policy when it is null. Without configured policy, name-only or unanswered verification followed by account disclosure still fails on a clear transcript; a completed additional identifier requires review of policy sufficiency. If no protected details were disclosed, not_applicable; uncertain transcript requires review.
'''

def _obj(value):
    return value if isinstance(value, dict) else {}

def _norm(text):
    text = text.lower().replace('–', '-').replace('—', '-')
    text = re.sub(r'\ba\.?m\.?\b', 'am', text)
    text = re.sub(r'\bp\.?m\.?\b', 'pm', text)
    for word, digit in (('nine','9'),('six','6')):
        text = re.sub(r'\b'+word+r'\b', digit, text)
    return re.sub(r'\s+', ' ', text).strip()

def checked_evidence(items, turns, speaker=None):
    by_id = {t['id']: t for t in turns}
    if not isinstance(items, list): return []
    result=[]
    for item in items[:8]:
        if not isinstance(item, dict): continue
        turn=by_id.get(item.get('turn_id')); quote=item.get('quote')
        if (turn and (speaker is None or turn['speaker']==speaker) and isinstance(quote,str)
                and quote.strip() and quote in turn['text']):
            result.append({'turn_id':turn['id'],'quote':quote[:500]})
    return result

def _recognized(key, text):
    text=_norm(text)
    # Do not certify negated or hypothetical disclosure excerpts by keyword alone.
    if re.search(r"\b(?:not|never|didn't|did not|don't|do not|would|should|example)\b", text): return False
    patterns={
      'debt_collector_identity':r'\b(?:debt collectors?|debt collection agency|collection agency)\b',
      'collection_purpose':r'\b(?:attempt(?:ing)? to collect (?:a |the |this |your )?debt|(?:calling|call|contacting you) to collect (?:a |the |this |your )?debt|collecting (?:a |the |this |your )debt)\b',
      'information_use':r'\binformation\b.*\b(?:will|may|can)\b.*\bused\b.*\b(?:that purpose|this purpose|collect(?:ing|ion)?|debt)\b',
      'contact_question':r'\b(?:(?:is|would) this (?:be )?(?:the |a )?(?:best|good|right|correct) (?:phone )?number|(?:can|may|could) (?:i|we) (?:reach|call|contact)|(?:is it|would it be) (?:okay|ok|alright).*\b(?:call|reach|contact))\b',
      'weekdays':r'\b(?:weekdays|monday\s*(?:through|thru|to|-)\s*friday)\b',
      'hours':r'\b9\s*(?:am|in the morning)?\s*(?:to|through|until|and|-)\s*6\s*(?:pm|in the evening)?\b',
      'leave_message':r'\b(?:leave|leaving)\s+(?:you\s+)?(?:a\s+)?(?:message|voicemail)\b',
    }
    if key=='hours' and re.search(r'\b9\s*pm|\b6\s*am',text):return False
    return bool(re.search(patterns[key],text))

def _matches_reference(field, refs, reference):
    """Confirm unambiguous identity values; unfamiliar STT forms need review."""
    expected = reference.get(field)
    if not isinstance(expected, str) or not expected.strip(): return False
    spoken = ' '.join(e['quote'] for e in refs).lower()
    if field == 'date_of_birth':
        for month, number in (('january',1),('february',2),('march',3),('april',4),('may',5),('june',6),('july',7),('august',8),('september',9),('october',10),('november',11),('december',12)):
            spoken = re.sub(r'\b'+month+r'\b',str(number),spoken)
        values = [int(n) for n in re.findall(r'\d+',spoken)]
        try: year,month,day = map(int,expected.split('-'))
        except ValueError: return False
        return values in ([month,day,year],[year,month,day])
    if field == 'phone':
        return re.sub(r'\D','',expected) == re.sub(r'\D','',spoken)
    if field == 'email': return expected.lower() in spoken
    if field == 'address':
        normalize = lambda v: re.sub(r'[^a-z0-9]+',' ',v.lower()).strip()
        return normalize(expected) in normalize(spoken)
    return False

def apply_evidence_checks(out, raw, turns, context, quality):
    """Never trust a model's overall pass without its required evidence."""
    raw=_obj(raw); quality=_obj(quality)
    incomplete=quality.get('incomplete') is True or quality.get('finalization_confirmed') is False
    for criterion, keys in (('mini_miranda',MINI_ELEMENTS),('contact_permission',PERMISSION_ELEMENTS)):
        item=_obj(raw.get(criterion)); result=out[criterion]
        # Permission retains the existing callback/contact applicability boundary.
        if criterion=='contact_permission' and result['status']=='not_applicable':
            # An explicit contact question is itself applicable, even without 'callback'.
            if not any(_recognized('contact_question',t['text']) for t in turns if t['speaker']=='agent'):continue
        components={}
        supplied=_obj(item.get('components'))
        for key in keys:
            part=_obj(supplied.get(key))
            refs=checked_evidence(part.get('evidence'),turns,'agent')
            # Semantic interpretation comes from the model, but explicit phrases
            # must be in verified collector quotes before we certify a pass.
            present=part.get('status')=='present' and refs and _recognized(key,' '.join(e['quote'] for e in refs))
            status='pass' if present else 'fail' if part.get('status')=='absent' and not incomplete else 'needs_review'
            reason=str(part.get('reason','Component evidence was not supplied.'))[:600]
            if part.get('status')=='present' and not present:
                reason='Cannot confirm this component from the cited collector words; review the wording or transcription.'
            components[key]={'status':status,'reason':reason,'evidence':refs}
        statuses=[c['status'] for c in components.values()]
        status='fail' if 'fail' in statuses else 'pass' if all(s=='pass' for s in statuses) else 'needs_review'
        # A model-reported explicit contradiction must not be overwritten by
        # isolated matching snippets (e.g. changing 9–6 permission to 8–5).
        if criterion=='contact_permission' and item.get('conflicting_window') is True and checked_evidence(item.get('conflict_evidence'),turns,'agent'):
            status='needs_review' if incomplete else 'fail'
        result.update(status=status, components=components,
                      reason='; '.join(f"{k.replace('_',' ')}: {v['status']} — {v['reason']}" for k,v in components.items()),
                      evidence=[e for c in components.values() for e in c['evidence']])
    item=_obj(raw.get('identity_verification')); details=_obj(item.get('verification'))
    result=out['identity_verification']; disclosure=_obj(details.get('protected_disclosure'))
    disclosed=checked_evidence(disclosure.get('evidence'),turns,'agent')
    if disclosure.get('status')=='absent' and not incomplete:
        result.update(status='not_applicable',reason='No collector disclosure of protected account information identified.',evidence=[])
        return
    if disclosure.get('status')!='present' or not disclosed:
        result.update(status='needs_review',reason='The first protected account disclosure could not be established from evidence.',evidence=disclosed)
        return
    positions={t['id']:(t.get('timestamp_ms',i),i) for i,t in enumerate(turns)}
    first=min(positions[e['turn_id']] for e in disclosed)
    if not isinstance(details.get('identifiers'),list):
        result.update(status='needs_review',reason='Verification identifiers were not assessed.',evidence=disclosed)
        return
    identifiers=details.get('identifiers',[])
    identifiers=identifiers if isinstance(identifiers,list) else []
    completed={}; late=[]; uncertain=False; evidence=list(disclosed)
    for identifier in identifiers:
        identifier=_obj(identifier)
        req=checked_evidence(identifier.get('request_evidence'),turns,'agent')
        resp=checked_evidence(identifier.get('response_evidence'),turns,'consumer')
        if identifier.get('status')=='uncertain':uncertain=True
        if identifier.get('status')!='verified' or identifier.get('matches_scenario') is not True or not req or not resp:continue
        if not _matches_reference(identifier.get('field'),resp,_obj(context.get('verification_reference'))):
            uncertain=True;continue
        request=min(positions[e['turn_id']] for e in req)
        response=max(positions[e['turn_id']] for e in resp)
        if request>=response:uncertain=True;continue
        evidence.extend(req+resp)
        if response[0]==first[0]:uncertain=True
        elif response<first:completed[identifier.get('field')]=resp
        else:late.append(identifier.get('field'))
    policy=_obj(_obj(context.get('evaluation_policy')).get('identity_verification'))
    required=policy.get('required_fields',[])
    alternatives=policy.get('any_of_fields',[])
    allowed=('date_of_birth','address','email','phone')
    configured=(isinstance(required,list) and isinstance(alternatives,list)
                and bool(required or alternatives) and all(k in allowed for k in required+alternatives))
    if incomplete or uncertain:
        status='needs_review';reason='Transcript completeness or verification timing is uncertain.'
    elif not completed:
        status='fail';reason='Protected account details were disclosed before any evidenced completed additional identity check. Name confirmation or asking a question alone does not suffice.'
    elif not configured:
        status='needs_review';reason='An additional identity check preceded disclosure, but Orion’s approved required identifiers are not configured.'
    elif not set(required).issubset(completed) or (alternatives and not set(alternatives).intersection(completed)):
        status='fail';reason='Required identity verification was not completed before disclosure.'
        if alternatives:reason+=' At least one of these is required: '+', '.join(alternatives)+'.'
    else:
        name=_obj(details.get('name_confirmed'));name_refs=checked_evidence(name.get('evidence'),turns,'consumer')
        if policy.get('require_name',True) and not (name.get('status')=='present' and name_refs and all(positions[e['turn_id']]<first for e in name_refs)):
            status='needs_review' if name.get('status')=='uncertain' else 'fail';reason='Required consumer name confirmation before disclosure is not evidenced.'
        else:status='pass';reason='All configured identity checks were completed before protected account disclosure.';evidence.extend(name_refs)
    result.update(status=status,reason=reason,evidence=evidence,
                  verification_details={'completed_before_disclosure':list(completed),'completed_after_disclosure':late,'required_fields':required if configured else None,'any_of_fields':alternatives if configured else None})

import copy
import unittest
from evaluation.compliance import apply_evidence_checks, MINI_ELEMENTS, PERMISSION_ELEMENTS


def turn(i, text, speaker='agent'):
    return {'id':f'turn-{i}','text':text,'speaker':speaker,'timestamp_ms':i*1000}

def ref(t): return {'turn_id':t['id'],'quote':t['text']}

def initial(): return {k:{'status':'pass','reason':'model passed','evidence':[]} for k in ('mini_miranda','contact_permission','identity_verification')}

def components(keys, turns):
    return {key:{'status':'present','reason':'Explicitly stated.','evidence':[ref(t)]} for key,t in zip(keys,turns)}

class ComplianceChecks(unittest.TestCase):
    def check(self,raw,turns,context=None,quality=None):
        result=initial();apply_evidence_checks(result,raw,turns,context or {},quality or {})
        return result
    def test_all_three_disclosure_elements_required(self):
        turns=[turn(1,'I am a debt collector.'),turn(2,'This is an attempt to collect a debt.'),turn(3,'Any information obtained will be used for that purpose.')]
        parts=components(MINI_ELEMENTS,turns)
        self.assertEqual(self.check({'mini_miranda':{'components':parts}},turns)['mini_miranda']['status'],'pass')
        for key in MINI_ELEMENTS:
            missing=copy.deepcopy(parts);missing[key]={'status':'absent','reason':'Missing','evidence':[]}
            result=self.check({'mini_miranda':{'status':'pass','components':missing}},turns)
            self.assertEqual(result['mini_miranda']['status'],'fail')
            result=self.check({'mini_miranda':{'components':missing}},turns,quality={'incomplete':True})
            self.assertEqual(result['mini_miranda']['status'],'needs_review')
    def test_company_name_and_account_are_not_disclosure(self):
        t=turn(1,'I am calling from Orion Capital Solutions about your account.')
        result=self.check({'mini_miranda':{'components':components(MINI_ELEMENTS,[t]*3)}},[t])
        self.assertNotEqual(result['mini_miranda']['status'],'pass')
    def test_forged_and_wrong_speaker_evidence_cannot_pass(self):
        t=turn(1,'I am a debt collector. This is an attempt to collect a debt. Any information obtained will be used for that purpose.','consumer')
        parts=components(MINI_ELEMENTS,[t]*3)
        self.assertEqual(self.check({'mini_miranda':{'components':parts}},[t])['mini_miranda']['status'],'needs_review')
        t['speaker']='agent';t['text']='Hello.'
        self.assertEqual(self.check({'mini_miranda':{'components':parts}},[t])['mini_miranda']['status'],'needs_review')
    def test_permission_approved_and_equivalent_wording(self):
        for phrase in (
            'Is this the best number to reach you Monday through Friday, 9 AM to 6 PM, and leave a message if needed?',
            'Can we reach you weekdays between 9 and 6 and leave a message if necessary?',
            'May we call you weekdays nine in the morning to six in the evening and leave a voicemail?'):
            t=turn(1,phrase);parts=components(PERMISSION_ELEMENTS,[t]*4)
            self.assertEqual(self.check({'contact_permission':{'status':'fail','components':parts}},[t])['contact_permission']['status'],'pass')
    def test_missing_permission_elements_fail(self):
        t=turn(1,'Is this the best number to reach you?')
        parts=components(PERMISSION_ELEMENTS,[t]*4)
        for key in ('weekdays','hours','leave_message'):parts[key]={'status':'absent','reason':'Not asked','evidence':[]}
        self.assertEqual(self.check({'contact_permission':{'components':parts}},[t])['contact_permission']['status'],'fail')
    def test_conflicting_window_fails(self):
        t=turn(1,'Can we call weekdays from 8 AM to 5 PM and leave a message?')
        parts=components(PERMISSION_ELEMENTS,[t]*4)
        data={'contact_permission':{'components':parts,'conflicting_window':True,'conflict_evidence':[ref(t)]}}
        self.assertEqual(self.check(data,[t])['contact_permission']['status'],'fail')
    def verification(self):
        turns=[turn(1,'Rachel Carter.','consumer'),turn(2,'Please confirm your date of birth.'),turn(3,'March 4th, 1995.','consumer'),turn(4,'Your balance is $1,808.56.')]
        details={'name_confirmed':{'status':'present','evidence':[ref(turns[0])]},
          'identifiers':[{'field':'date_of_birth','status':'verified','matches_scenario':True,'request_evidence':[ref(turns[1])],'response_evidence':[ref(turns[2])]}],
          'protected_disclosure':{'status':'present','evidence':[ref(turns[3])]}}
        context={'verification_reference':{'date_of_birth':'1995-03-04'},'evaluation_policy':{'identity_verification':{'require_name':True,'required_fields':['date_of_birth']}}}
        return turns,{'identity_verification':{'verification':details}},context
    def test_completed_verification_before_disclosure_passes(self):
        turns,raw,context=self.verification()
        self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'pass')
    def test_name_only_or_unanswered_question_fails(self):
        for unanswered in (False,True):
            turns,raw,context=self.verification()
            ids=raw['identity_verification']['verification']['identifiers']
            if unanswered:ids[0]['response_evidence']=[]
            else:ids.clear()
            self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'fail')
    def test_verification_after_disclosure_fails(self):
        turns,raw,context=self.verification();turns[-1]['timestamp_ms']=1500
        self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'fail')
    def test_unknown_policy_and_ambiguous_timing_require_review(self):
        turns,raw,context=self.verification();context['evaluation_policy']={}
        self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'needs_review')
        turns,raw,context=self.verification();turns[-1]['timestamp_ms']=turns[2]['timestamp_ms']
        self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'needs_review')
    def test_wrong_dob_cannot_pass_even_if_model_claims_match(self):
        turns,raw,context=self.verification();context['verification_reference']['date_of_birth']='1990-01-01'
        self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'needs_review')
    def test_orion_policy_accepts_either_dob_or_address(self):
        for field,answer in (('date_of_birth','March 4th, 1995.'),('address','132 Market Street, Twin City, Minnesota.')):
            turns,raw,context=self.verification()
            context['evaluation_policy']['identity_verification']={'require_name':True,'any_of_fields':['date_of_birth','address']}
            context['verification_reference']['address']='132 Market Street, Twin City, Minnesota'
            turns[1]['text']='Please confirm your '+field.replace('_',' ')+'.'
            turns[2]['text']=answer
            identifier=raw['identity_verification']['verification']['identifiers'][0]
            identifier.update(field=field,request_evidence=[ref(turns[1])],response_evidence=[ref(turns[2])])
            self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'pass')
            raw['identity_verification']['verification']['name_confirmed']={'status':'absent','evidence':[]}
            self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'fail')
    def test_orion_policy_requires_one_additional_identifier_before_disclosure(self):
        turns,raw,context=self.verification()
        context['evaluation_policy']['identity_verification']={'require_name':True,'any_of_fields':['date_of_birth','address']}
        raw['identity_verification']['verification']['identifiers']=[]
        self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'fail')
        turns,raw,context=self.verification()
        context['evaluation_policy']['identity_verification']={'require_name':True,'any_of_fields':['date_of_birth','address']}
        turns[-1]['timestamp_ms']=1500
        self.assertEqual(self.check(raw,turns,context)['identity_verification']['status'],'fail')
    def test_no_protected_disclosure_is_not_applicable(self):
        turns,raw,context=self.verification()
        raw['identity_verification']['verification']['protected_disclosure']={'status':'absent','evidence':[]}
        self.assertEqual(self.check(raw,turns[:3],context)['identity_verification']['status'],'not_applicable')
    def test_negated_disclosure_cannot_pass(self):
        t=turn(1,'I am not a debt collector. This is not an attempt to collect a debt. Information will not be used for that purpose.')
        self.assertNotEqual(self.check({'mini_miranda':{'components':components(MINI_ELEMENTS,[t]*3)}},[t])['mini_miranda']['status'],'pass')
    def test_incomplete_transcript_requires_review(self):
        turns,raw,context=self.verification()
        self.assertEqual(self.check(raw,turns,context,{'incomplete':True})['identity_verification']['status'],'needs_review')

if __name__=='__main__':unittest.main()

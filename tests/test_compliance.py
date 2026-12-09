import copy
import unittest
from evaluation.compliance import apply_evidence_checks, PERMISSION_ELEMENTS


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
    def test_mini_miranda_is_single_presence_check(self):
        t=turn(1,'This is an attempt to collect a debt.')
        result=self.check({'mini_miranda':{'status':'pass','evidence':[ref(t)]}},[t])['mini_miranda']
        self.assertEqual(result['status'],'pass')
        self.assertNotIn('components',result)
    def test_missing_mini_miranda_fails(self):
        t=turn(1,'Hello from Orion.')
        result=self.check({'mini_miranda':{'status':'fail','evidence':[]}},[t])
        self.assertEqual(result['mini_miranda']['status'],'fail')
    def test_mini_miranda_pass_requires_real_collector_evidence(self):
        for speaker in ('agent','consumer'):
            t=turn(1,'Hello.',speaker)
            result=self.check({'mini_miranda':{'status':'pass','evidence':[{'turn_id':'turn-1','quote':'This is an attempt to collect a debt.'}]}},[t])
            self.assertEqual(result['mini_miranda']['status'],'needs_review')
        t=turn(1,'This is an attempt to collect a debt.','consumer')
        self.assertEqual(self.check({'mini_miranda':{'status':'pass','evidence':[ref(t)]}},[t])['mini_miranda']['status'],'needs_review')
    def test_full_name_overrides_incorrect_model_failure(self):
        for phrase in ("This is Aditya Devedi from Orion Capital Solutions", "Hi, my name is Aditya Devedi", "I'm Daniel Morgan", "Daniel Morgan speaking", "This is María O’Neill from Orion"):
            result=self.check({'collector_full_name':{'status':'fail'}},[turn(1,phrase)])
            self.assertEqual(result['collector_full_name']['status'],'pass',phrase)
    def test_company_consumer_and_first_name_are_not_full_name(self):
        for phrase,speaker in (("This is Orion Capital Solutions",'agent'),("This is a debt collector",'agent'),("This is Aditya from Orion",'agent'),("My name is Rachel Carter",'consumer')):
            result=self.check({'collector_full_name':{'status':'fail'}},[turn(1,phrase,speaker)])
            self.assertEqual(result['collector_full_name']['status'],'fail',phrase)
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
    def test_name_and_answer_pass_without_disclosure_or_policy(self):
        turns,raw,context=self.verification()
        raw['identity_verification']['verification'].pop('protected_disclosure')
        self.assertEqual(self.check(raw,turns)['identity_verification']['status'],'pass')
    def test_identity_requires_name_and_consumer_answer(self):
        for missing in ('name','answer'):
            turns,raw,context=self.verification()
            details=raw['identity_verification']['verification']
            if missing=='name':details['name_confirmed']['status']='absent'
            else:details['identifiers'][0]['response_evidence']=[]
            self.assertEqual(self.check(raw,turns)['identity_verification']['status'],'fail')
    def test_address_alternative_and_late_answer_pass(self):
        turns,raw,context=self.verification()
        turns[2]['text']='132 Market Street'
        identifier=raw['identity_verification']['verification']['identifiers'][0]
        identifier.update(field='address',response_evidence=[ref(turns[2])])
        turns[-1]['timestamp_ms']=0
        self.assertEqual(self.check(raw,turns)['identity_verification']['status'],'pass')
    def test_nicole_and_misty_full_introductions_with_first_name_prompt(self):
        for name,phrase in (
            ('Nicole', 'Hi, this is Nicole Greenberg on a monitored and recorded line.'),
            ('Nicole', "my name's Nicole Greenberg"),
            ('Nicole Greenberg', "my name’s Nicole Greenberg"),
            ('Misty', 'Rachel, my name is Misty Watkins on a recorded and monitored line.'),
        ):
            result=self.check({'collector_full_name':{'status':'fail'}},[turn(1,phrase)],{'collector_name':name})['collector_full_name']
            self.assertEqual(result['status'],'pass',phrase)
    def test_first_name_prompt_does_not_replace_spoken_surname(self):
        for phrase,speaker in (("My name's Nicole",'agent'),('This is Rachel Carter','agent'),("My name's Nicole Greenberg",'consumer')):
            result=self.check({'collector_full_name':{'status':'fail'}},[turn(1,phrase,speaker)],{'collector_name':'Nicole'})['collector_full_name']
            self.assertEqual(result['status'],'fail',phrase)

    def test_expected_collector_name_ignores_consumer_name_and_accepts_transcription(self):
        turns=[turn(1,'Hi, this is Rachel Carter'),turn(2,'Yes, this is Rachel','consumer'),
               turn(3,'Hi, this is Aditya Devedi from Orion Capital Solutions')]
        result=self.check({},turns,{'collector_name':'Aditya Dwibedi'})['collector_full_name']
        self.assertEqual(result['status'],'pass')
        self.assertIn('Aditya Devedi',result['reason'])
        self.assertEqual(result['evidence'][0]['turn_id'],'turn-3')
        result=self.check({'collector_full_name':{'status':'pass','evidence':[ref(turns[0])]}},turns[:2],{'collector_name':'Aditya Dwibedi'})['collector_full_name']
        self.assertNotEqual(result['status'],'pass')

if __name__=='__main__':unittest.main()

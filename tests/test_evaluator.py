"""Offline checks: no provider credentials or network requests."""
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('reviewer_under_test', ROOT/'evaluation/evaluator.py')
module = importlib.util.module_from_spec(spec)
with patch.dict(sys.modules, {'httpx': SimpleNamespace()}):
    spec.loader.exec_module(module)

class EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.turns = [{'id':'turn-1', 'speaker':'agent', 'text':'Can you pay $200 on Friday?', 'timestamp_ms':0}]
    def test_missing_and_malformed_results_are_unscored(self):
        for value in (None, [], {'compliance':[], 'performance':None}):
            result=module.normalize_result(value,self.turns)
            self.assertEqual(set(result['performance']),set(module.PERFORMANCE))
            self.assertTrue(all(x['score'] is None for x in result['performance'].values()))
    def test_scores_and_quotes_are_validated(self):
        data={'performance':{'closing':{'status':'scored','score':True,'evidence':[
            {'turn_id':'turn-1','quote':'fabricated'}, {'turn_id':'missing','quote':'Can'},
            {'turn_id':'turn-1','quote':'$200 on Friday'}]}},
            'mistakes':[{'issue':'invented','alternative':'invented','evidence':[]}]}
        result=module.normalize_result(data,self.turns)
        self.assertIsNone(result['performance']['closing']['score'])
        self.assertEqual(result['performance']['closing']['evidence'],[{'turn_id':'turn-1','quote':'$200 on Friday'}])
        self.assertEqual(result['mistakes'],[])
    def test_contact_permission_does_not_require_client_configuration(self):
        data={'compliance':{'contact_permission':{'status':'fail'}, 'payment_security':{'status':'pass'}}}
        result=module.normalize_result(data,self.turns,{'evaluation_policy':{}})
        self.assertEqual(result['compliance']['contact_permission']['status'],'needs_review')
        self.assertEqual(result['compliance']['payment_security']['status'],'needs_review')
    def test_payload_preserves_spoken_payment_details_and_server_facts(self):
        owner=self
        class Client:
            def __init__(self,**kwargs): pass
            async def __aenter__(self): return self
            async def __aexit__(self,*args): pass
            async def post(self,url,**kwargs):
                owner.payload=kwargs['json']
                return SimpleNamespace(raise_for_status=lambda:None,json=lambda:{'choices':[{'message':{'content':'{}'}}]})
        scenario=json.loads((ROOT/'scenarios.json').read_text())[0]
        self.turns += [
            {'id':'turn-2','speaker':'agent','text':'What is your debit card number?'},
            {'id':'turn-3','speaker':'consumer','text':'4117 8272 9473 6624, expires 12/30, code 872.'},
            {'id':'turn-4','speaker':'consumer','text':'Yes, I agree to pay $200 Friday.'}
        ]
        with patch.object(module,'httpx',SimpleNamespace(AsyncClient=Client)), patch.dict(os.environ,{'OPENAI_API_KEY':'offline-placeholder'}):
            asyncio.run(module.evaluate(self.turns,{}, {},scenario))
        payload=json.loads(self.payload['messages'][1]['content'])
        self.assertEqual(payload['scenario']['account'],scenario['account'])
        self.assertEqual(payload['scenario']['verification_reference']['date_of_birth'],scenario['consumer']['date_of_birth'])
        self.assertNotIn('mock_payment_card',payload['scenario'])
        self.assertNotIn('hidden_facts',payload['scenario'])
        self.assertEqual(payload['turns'],self.turns)

if __name__=='__main__': unittest.main()

import json
import unittest
from unittest.mock import patch

from scripts.cloud_agent import patch_agent

class PatchAgentFallbackTests(unittest.TestCase):
    def test_free_fallback_is_used_after_transient_primary_failure(self):
        envelope={'success':True,'result':{'response':json.dumps({'summary':'safe','changes':[]})}}
        with patch.object(patch_agent,'_request_model',side_effect=[
            patch_agent.InferenceUnavailable('timeout'),
            patch_agent.InferenceUnavailable('timeout'),
            patch_agent.InferenceUnavailable('timeout'),
            envelope,
        ]) as request, patch('time.sleep'):
            result=patch_agent.call_model('account','token','task','app','project',['app.py'],[])
        self.assertEqual(result['summary'],'safe')
        self.assertEqual(
            [call.args[2] for call in request.call_args_list],
            [patch_agent.MODEL] * patch_agent.MODEL_ATTEMPTS + [patch_agent.FALLBACK_MODEL],
        )

    def test_daily_free_quota_error_stops_without_second_model_call(self):
        with patch.object(patch_agent,'_request_model',side_effect=RuntimeError('daily free allocation exhausted')) as request:
            with self.assertRaises(RuntimeError):
                patch_agent.call_model('account','token','task','app','project',['app.py'],[])
        request.assert_called_once()

    def test_invalid_primary_output_falls_back(self):
        valid={'success':True,'result':{'response':json.dumps({'summary':'fallback','changes':[]})}}
        invalid={'success':True,'result':{'response':'not json'}}
        with patch.object(patch_agent,'_request_model',side_effect=[invalid] * patch_agent.MODEL_ATTEMPTS + [valid]) as request, patch('time.sleep'):
            result=patch_agent.call_model('account','token','task','app','project',['app.py'],[])
        self.assertEqual(result['summary'],'fallback')
        self.assertEqual(
            [call.args[2] for call in request.call_args_list],
            [patch_agent.MODEL] * patch_agent.MODEL_ATTEMPTS + [patch_agent.FALLBACK_MODEL],
        )

if __name__=='__main__': unittest.main()

import copy
import unittest

from scripts.cloud_agent.structured_output_retry import recover_structured_output


class InvalidResponse(ValueError):
    pass

def valid_accept(envelope):
    if envelope.get("valid") is not True:
        raise InvalidResponse("invalid JSON/schema response")
    return {"accepted": True}


class StructuredOutputRetryTests(unittest.TestCase):
    def test_invalid_response_gets_one_corrective_retry_and_can_succeed(self):
        payload = {"messages": [{"role": "user", "content": "return JSON"}]}
        requests = []
        def invoke(request):
            requests.append(copy.deepcopy(request))
            return {"valid": len(requests) == 2}
        result = recover_structured_output(invoke, payload, valid_accept, InvalidResponse, "test")
        self.assertEqual(result, {"accepted": True})
        self.assertEqual(len(requests), 2)
        self.assertIn("CORRECTIVE FORMAT RETRY", requests[1]["messages"][0]["content"])
        self.assertIn("invalid JSON/schema response", requests[1]["messages"][0]["content"])
        self.assertEqual(payload["messages"][0]["content"], "return JSON")

    def test_retry_exhaustion_stops_after_exactly_two_calls(self):
        calls = []
        def invoke(request):
            calls.append(request)
            return {"valid": False}
        with self.assertRaisesRegex(InvalidResponse, "invalid JSON"):
            recover_structured_output(invoke, {"messages": [{"role": "user", "content": "JSON"}]},
                                      valid_accept, InvalidResponse, "test")
        self.assertEqual(len(calls), 2)

    def test_second_invalid_response_causes_final_failure(self):
        calls = []
        def invoke(request):
            calls.append(copy.deepcopy(request))
            # Both initial and retry calls return invalid response
            return {"valid": False}
        
        # Expect failure after the second attempt (total 2 calls: initial + 1 retry)
        with self.assertRaisesRegex(InvalidResponse, "invalid JSON/schema response"):
            recover_structured_output(invoke, {"messages": [{"role": "user", "content": "JSON"}]},
                                      valid_accept, InvalidResponse, "test")
        self.assertEqual(len(calls), 2)

    def test_refusal_is_not_retried(self):
        calls = []
        def accept(_):
            raise InvalidResponse("Provider declined the requested patch")
        with self.assertRaisesRegex(InvalidResponse, "declined"):
            recover_structured_output(lambda p: calls.append(p) or {}, 
                                      {"messages": [{"role": "user", "content": "task"}]},
                                      accept, InvalidResponse, "test")
        self.assertEqual(len(calls), 1)

    def test_quota_or_permanent_provider_error_is_not_retried(self):
        calls = []
        def invoke(_):
            calls.append(True)
            raise RuntimeError("account quota exhausted")
        with self.assertRaisesRegex(RuntimeError, "quota"):
            recover_structured_output(invoke, {"messages": [{"role": "user", "content": "task"}]},
                                      valid_accept, InvalidResponse, "test")
        self.assertEqual(len(calls), 1)

    def test_retry_payload_is_not_an_identical_request(self):
        requests = []
        def invoke(payload):
            requests.append(copy.deepcopy(payload))
            return {"valid": False}
        with self.assertRaises(InvalidResponse):
            recover_structured_output(invoke, {"messages": [{"role": "user", "content": "task"}]},
                                      valid_accept, InvalidResponse, "test")
        self.assertEqual(len(requests), 2)
        self.assertNotEqual(requests[0], requests[1])

    def test_malformed_payload_no_messages_list_is_not_retried(self):
        calls = []
        def invoke(request):
            calls.append(copy.deepcopy(request))
            return {"valid": False}
        
        # Initial call fails validation, should not retry as structure is fundamentally wrong for retry logic
        with self.assertRaises(InvalidResponse):
            recover_structured_output(invoke, {}, valid_accept, InvalidResponse, "test")
        self.assertEqual(len(calls), 1)

    def test_malformed_payload_no_user_message_is_not_retried(self):
        calls = []
        def invoke(request):
            calls.append(copy.deepcopy(request))
            return {"valid": False}
        
        # Initial call fails validation because messages list exists but lacks a user message with string content
        payload = {"messages": [{"role": "system", "content": "system"}]}
        with self.assertRaises(InvalidResponse):
            recover_structured_output(invoke, payload, valid_accept, InvalidResponse, "test")
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()

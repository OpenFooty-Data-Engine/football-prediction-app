# OpenFooty E2E Single Fixture Acceptance Matrix (2026-12-05)

## Conclusion
NO END-TO-END PASS.

## Provider Status
- OpenFooty: Not a current result or learning provider.
- ESPN: Not a current result or learning provider.

## Fixture Status
- Everton-Fulham: Quarantined and not prediction-ready.

## Verification Notes
- All readiness gates (e.g., engine_prediction_readiness_gate.py:133) remain blocked.
- Feature adapters (e.g., openfooty_feature_adapter.py:75) explicitly assign None to model score fields.
- Learning dataset ingestion (learning_dataset.py:100) excludes unsupported providers.
- Result synchronization (free_fixture_result_sync.py:517) enforces namespaced IDs and provider allowlists.
- Prediction evaluation (prediction_evaluation.py:587) requires a minimum sample size that is not met.

# Engine-to-app competition-season readiness bridge

- Generated: 2026-11-30T19:17:49.248612Z
- Decision: NOT_PREDICTION_READY
- App rows: 7
- Approved crosswalk mappings: 0
- Prediction-ready rows: 0

| App competition | App season | Join status | Effective status |
|---|---|---|---|
|  |  | MISSING_APP_CANONICAL_IDENTITY | not_ready |
|  |  | MISSING_APP_CANONICAL_IDENTITY | not_ready |
|  |  | MISSING_APP_CANONICAL_IDENTITY | not_ready |
|  |  | MISSING_APP_CANONICAL_IDENTITY | not_ready |
|  |  | MISSING_APP_CANONICAL_IDENTITY | not_ready |
|  |  | MISSING_APP_CANONICAL_IDENTITY | not_ready |
|  |  | MISSING_APP_CANONICAL_IDENTITY | not_ready |

## Safeguards

- Read-only: no fixture promotion, database writes, prediction-ledger writes, model training or model-weight changes.
- Global engine readiness remains a hard gate; identity joins alone cannot activate prediction.
- Names, season labels and provider-native IDs are not join keys.

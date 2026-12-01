# Engine-to-app competition-season readiness bridge

- Generated: 2026-12-01T15:07:10.095902Z
- Decision: NOT_PREDICTION_READY
- App rows: 7
- Approved crosswalk mappings: 0
- Prediction-ready rows: 0

| App competition | App season | Join status | Effective status |
|---|---|---|---|
| Premier League | 2025/2026 | MISSING_APP_CANONICAL_IDENTITY | not_ready |
| Premier League | 2026/2027 | MISSING_APP_CANONICAL_IDENTITY | not_ready |
| Serie A | 2025/2026 | MISSING_APP_CANONICAL_IDENTITY | not_ready |
| Serie A | 2026/2027 | MISSING_APP_CANONICAL_IDENTITY | not_ready |
| La Liga | 2025/2026 | MISSING_APP_CANONICAL_IDENTITY | not_ready |
| La Liga | 2026/2027 | MISSING_APP_CANONICAL_IDENTITY | not_ready |
| La Liga 2 | 2026/2027 | MISSING_APP_CANONICAL_IDENTITY | not_ready |

## Safeguards

- Read-only: no fixture promotion, database writes, prediction-ledger writes, model training or model-weight changes.
- Global engine readiness remains a hard gate; identity joins alone cannot activate prediction.
- Names, season labels and provider-native IDs are not join keys.

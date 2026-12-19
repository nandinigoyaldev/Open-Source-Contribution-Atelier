# Content Read Endpoint k6 Load Test

Repeatable k6 load test for the most-hit read endpoint in backend/apps/content.

## Prerequisites
- Install k6: https://k6.io/docs/get-started/installation/
- Ensure the backend server is running and seeded with seed-data.json (deterministic seed: 42).

## Run Locally
k6 run backend/k6/content-read-load-test.js

## Run Against Staging
BASE_URL=https://staging.example.com CONTENT_ENDPOINT=/api/content/ TARGET_VUS=100 RAMP_UP=1m STEADY_STATE=3m P95_THRESHOLD_MS=400 ERROR_RATE_THRESHOLD=0.01 k6 run backend/k6/content-read-load-test.js

## Thresholds
- http_req_duration: p(95) < 500ms (configurable via P95_THRESHOLD_MS)
- http_req_failed: rate < 0.01 (configurable via ERROR_RATE_THRESHOLD)

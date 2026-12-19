import http from 'k6/http';
import { check, sleep } from 'k6';
import { SharedArray } from 'k6/data';

const seedData = new SharedArray('contentSeed', function () {
  return JSON.parse(open('./seed-data.json')).items;
});

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const ENDPOINT = __ENV.CONTENT_ENDPOINT || '/api/content/';
const TARGET_VUS = Number(__ENV.TARGET_VUS || 50);
const P95_MS = Number(__ENV.P95_THRESHOLD_MS || 500);
const MAX_ERROR_RATE = Number(__ENV.ERROR_RATE_THRESHOLD || 0.01);

export const options = {
  stages: [
    { duration: __ENV.RAMP_UP || '30s', target: TARGET_VUS },     // Ramp up
    { duration: __ENV.STEADY_STATE || '1m', target: TARGET_VUS }, // Steady state
    { duration: __ENV.RAMP_DOWN || '15s', target: 0 },            // Cool down
  ],
  thresholds: {
    http_req_duration: [`p(95)<${P95_MS}`],
    http_req_failed: [`rate<${MAX_ERROR_RATE}`],
  },
};

export default function () {
  const item = seedData[__ITER % seedData.length];
  const url = `${BASE_URL}${ENDPOINT}?category=${encodeURIComponent(item.category)}`;

  const res = http.get(url, {
    headers: { Accept: 'application/json' },
    tags: { endpoint: 'content_read' },
  });

  check(res, {
    'status is 200': (r) => r.status === 200,
    'body is not empty': (r) => r.body && r.body.length > 0,
  });

  sleep(0.5);
}

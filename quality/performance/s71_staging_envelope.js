// S71 k6 load script targeting the approved D22 staging envelope (ap-south-1).
// Do NOT run against production or without P3 staging authorization.
import http from "k6/http";
import { check, sleep } from "k6";

const BASE_URL = __ENV.STAGING_BASE_URL || "http://127.0.0.1:8000";

export const options = {
  scenarios: {
    d22_staging_envelope: {
      executor: "constant-arrival-rate",
      rate: 30,
      timeUnit: "1s",
      duration: "15m",
      preAllocatedVUs: 100,
      maxVUs: 150,
    },
  },
  thresholds: {
    http_req_failed: ["rate<0.005"], // < 0.5% unexpected 5xx/failures (D22)
    "http_req_duration{op:read}": ["p(95)<=350"], // reads p95 <= 350ms (D22)
    "http_req_duration{op:write}": ["p(95)<=600"], // writes p95 <= 600ms (D22)
  },
};

export default function () {
  const res = http.get(`${BASE_URL}/health/live`, { tags: { op: "read" } });
  check(res, { "status is 200": (r) => r.status === 200 });
  sleep(0.1);
}

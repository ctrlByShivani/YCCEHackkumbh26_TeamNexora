from __future__ import annotations

import argparse
import sys
import httpx


def run_smoke_tests(base_url: str) -> None:
    base = base_url.rstrip("/")
    with httpx.Client(timeout=10.0) as client:
        health = client.get(f"{base}/api/health")
        assert health.status_code == 200, f"/api/health failed: {health.status_code}"
        print("OK /api/health:", health.json()["status"])

        unauth = client.post(
            f"{base}/api/livekit/token",
            json={"language": "mr-IN", "topicId": "newtons-laws", "guestMode": False},
        )
        assert unauth.status_code == 401, f"Expected 401 unauthenticated, got {unauth.status_code}"
        print("OK /api/livekit/token auth guard returned 401")

        telemetry = client.get(f"{base}/api/telemetry")
        assert telemetry.status_code == 200, f"/api/telemetry failed: {telemetry.status_code}"
        print("OK /api/telemetry sampleCount:", telemetry.json()["sampleCount"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Smoke test Anuvad AI FastAPI backend")
    parser.add_argument("--base-url", default="http://localhost:8000")
    args = parser.parse_args()
    try:
        run_smoke_tests(args.base_url)
    except AssertionError as err:
        print("SMOKE TEST FAILED:", err, file=sys.stderr)
        sys.exit(1)

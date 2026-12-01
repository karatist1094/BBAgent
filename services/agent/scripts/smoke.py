import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path


def main() -> None:
    port = int(sys.argv[1])
    fixture_path = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "contract-examples"
        / "01-positive-readme-clarify.json"
    )
    fixture = json.loads(fixture_path.read_text(encoding="utf-8"))
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/steps",
        data=json.dumps(fixture["request"], ensure_ascii=False).encode("utf-8"),
        headers=fixture["headers"],
        method="POST",
    )
    for attempt in range(30):
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                status = response.status
                body = json.load(response)
            break
        except urllib.error.HTTPError as error:
            raise SystemExit(f"POST /steps returned HTTP {error.code}") from error
        except (urllib.error.URLError, ConnectionError, TimeoutError) as error:
            if attempt == 29:
                raise SystemExit(f"Agent did not respond on port {port}: {error}") from error
            time.sleep(1)

    if status != fixture["expected_http_status"] or body != fixture["expected_response"]:
        raise SystemExit(f"Unexpected response to the S6 fixture: HTTP {status} {body!r}")
    print("S6 container smoke test passed")


if __name__ == "__main__":
    main()

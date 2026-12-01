import os
from pathlib import Path

import uvicorn

from .api import BASE, create_app


def main() -> None:
    secret = os.environ.get("MX_DEMO_SECRET", "")
    director = os.environ.get("MX_DEMO_DIRECTOR_PASSWORD", "")
    accountant = os.environ.get("MX_DEMO_ACCOUNTANT_PASSWORD")
    db_path = Path(
        os.environ.get("MX_DEMO_DB", str(BASE / ".mx-state" / "demo.sqlite3"))
    )
    host = os.environ.get("MX_DEMO_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "::1"}:
        raise SystemExit("The synthetic MX demo runs on loopback only.")
    try:
        app = create_app(
            db_path,
            BASE / "app" / "mx_schemas",
            secret.encode(),
            director,
            accountant,
            kafka_bootstrap=os.environ.get("MX_KAFKA_BOOTSTRAP"),
        )
    except (OSError, ValueError) as error:
        raise SystemExit(f"Cannot start MX demo. {error}") from error
    uvicorn.run(
        app,
        host=host,
        port=int(os.environ.get("MX_DEMO_PORT", "8082")),
        access_log=False,
    )


if __name__ == "__main__":
    main()

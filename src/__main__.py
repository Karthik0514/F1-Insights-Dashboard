"""Command line: python -m src [serve|sync|check|admin]"""

import json
import logging
import sys

from . import admin, config, db, sync


def main():
    command = sys.argv[1] if len(sys.argv) > 1 else "serve"
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    db.init()
    if command == "serve":
        import uvicorn
        uvicorn.run("src.app:app", host=config.HOST, port=config.PORT, server_header=False)
    elif command == "sync":
        print("Updated seasons:", sync.sync(force=True))
    elif command == "check":
        bad = 0
        for m in db.rows("SELECT * FROM meta WHERE key LIKE 'problems:%' ORDER BY key"):
            problems = json.loads(m["value"])
            bad += len(problems)
            print(m["key"].split(":")[1], "OK" if not problems else "")
            for p in problems:
                print("   -", p)
        sys.exit(1 if bad else 0)
    elif command == "admin":
        print("Your private admin page:\n")
        print(f"    http://{config.HOST}:{config.PORT}/{admin.create()}\n")
        print("Open it within 24 hours and choose a password. Keep the address secret.")
        print("Running this command again makes a new address and switches this one off.")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()

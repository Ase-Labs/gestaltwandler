from __future__ import annotations

import json
import sys

from .capability_isolation import execute_capability_request, execute_transition_request


def main() -> int:
    request = json.loads(sys.stdin.read())
    kind = request.get("kind")
    if kind == "capability":
        result = execute_capability_request(request)
    elif kind == "transition":
        result = execute_transition_request(request)
    else:
        raise ValueError(f"Unsupported GW-020 isolation request kind: {kind}")
    sys.stdout.write(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

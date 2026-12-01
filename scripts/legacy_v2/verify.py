"""Verify committed original HTTP and parser evidence without databases or Node."""

import json
import subprocess
import sys
from collections import Counter

from tests.support.v2_evidence import HTTP_ROOT, load_http_cases, object_dict


def main() -> None:
    cases = load_http_cases()
    print(
        json.dumps(
            {
                "verifiedHttpCases": len(cases),
                "statuses": dict(
                    Counter(str(object_dict(case["response"])["status"]) for case in cases)
                ),
            }
        )
    )
    subprocess.run(
        [sys.executable, str(HTTP_ROOT.parent / "parser/verify-evidence.py")], check=True
    )


if __name__ == "__main__":
    main()

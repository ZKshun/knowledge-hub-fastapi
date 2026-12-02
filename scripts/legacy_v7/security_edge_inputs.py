"""Synthetic JWT inputs only; the original Node SDK owns all observations."""

import json
import sys
from importlib.metadata import version
from typing import cast

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def main() -> None:
    value = json.load(sys.stdin)
    key = cast(
        rsa.RSAPrivateKey,
        serialization.load_pem_private_key(value["privatePem"].encode("ascii"), password=None),
    )
    # Public library reconstruction deliberately drops the configured PSS
    # restrictions to construct a cryptographically valid, policy-invalid input.
    # This does not compute an original result and never archives a private key.
    unrestricted = key.private_numbers().private_key()
    token = jwt.encode(value["payload"], unrestricted, algorithm=value["algorithm"])
    json.dump(
        {
            "token": token,
            "inputGenerator": {
                "python": sys.version,
                "PyJWT": version("PyJWT"),
                "cryptography": version("cryptography"),
            },
        },
        sys.stdout,
    )


if __name__ == "__main__":
    main()

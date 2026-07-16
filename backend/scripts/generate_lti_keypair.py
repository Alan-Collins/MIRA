#!/usr/bin/env python3
"""Generate an RSA keypair for MIRA's LTI 1.3 tool identity.

Prints a PEM private key to stdout. Point ``MIRA_LTI_PRIVATE_KEY_PATH`` at the saved
file (or paste the PEM into ``MIRA_LTI_PRIVATE_KEY``), set a stable ``MIRA_LTI_KID``,
and MIRA will publish the matching public key at ``/lti/jwks``. Never commit the key.

Usage:
    uv run python scripts/generate_lti_keypair.py > lti_private_key.pem
    # then in .env:  MIRA_LTI_PRIVATE_KEY_PATH=lti_private_key.pem

Equivalent one-liner (no script needed):
    openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:2048 > lti_private_key.pem
"""

from __future__ import annotations

import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa


def main() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.TraditionalOpenSSL,
        encryption_algorithm=serialization.NoEncryption(),
    )
    sys.stdout.write(pem.decode("utf-8"))


if __name__ == "__main__":
    main()

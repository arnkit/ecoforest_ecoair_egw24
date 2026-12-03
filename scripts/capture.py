#!/usr/bin/env python3
"""Dump the read-only page operations of an Easynet EGW24 gateway.

Standard library only. Sends nothing but the read operations below.

    python3 scripts/capture.py https://10.1.15.151:8000 <serial>

The password is asked for interactively and never printed. The output holds
no credentials and can be shared to check the field mapping.
"""

import base64
import getpass
import ssl
import sys
import urllib.request

OPERATIONS = [2103, 2148, 2149, 2151, 1079, 2137, 2140]


def main() -> None:
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    host, user = sys.argv[1].rstrip("/"), sys.argv[2]
    password = getpass.getpass("Gateway password: ")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    context = ssl._create_unverified_context()  # self-signed gateway certificate

    for op in OPERATIONS:
        request = urllib.request.Request(
            host + "/recepcion_datos_4.cgi",
            data=f"idOperacion={op}".encode(),
            headers={"Authorization": f"Basic {token}"},
        )
        try:
            with urllib.request.urlopen(request, context=context, timeout=10) as response:
                text = response.read().decode(errors="replace")
        except Exception as err:  # noqa: BLE001
            text = f"<failed: {err}>"
        print(f"===== op {op}")
        for index, line in enumerate(text.strip().splitlines()):
            print(f"{index - 1:>3}  {line}")


if __name__ == "__main__":
    main()

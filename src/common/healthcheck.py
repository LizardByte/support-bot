"""Probe Support Bot's local HTTPS server from Docker."""

from http import HTTPStatus
from http.client import HTTPSConnection
import ssl


def main() -> int:
    """Return Docker's health status based on the local status endpoint."""
    context = ssl.create_default_context(cafile="/data/cert.pem")
    connection = HTTPSConnection("localhost", 8080, timeout=3, context=context)
    try:
        connection.request("GET", "/status")
        status = connection.getresponse().status
    finally:
        connection.close()

    if status == HTTPStatus.OK:
        return 0
    print(f"Status endpoint returned HTTP {status}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

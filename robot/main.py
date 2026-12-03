"""Start the robot: python -m robot.main"""

import logging
import socket
import sys

import uvicorn

from robot import config


def _listen_host(host):
    """Use dual-stack "::" when the system supports IPv6, else plain IPv4."""
    if host != "::":
        return host
    # Only Linux (the Pi) makes "::" accept IPv4 by default; elsewhere
    # (e.g. testing on Windows) stick to IPv4.
    if not sys.platform.startswith("linux"):
        return "0.0.0.0"
    try:
        with socket.socket(socket.AF_INET6, socket.SOCK_STREAM) as s:
            # Make sure IPv4 clients are accepted on the same socket too.
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            s.bind(("::", 0))
        return "::"
    except OSError:
        return "0.0.0.0"


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    uvicorn.run("robot.web.server:app", host=_listen_host(config.HOST),
                port=config.PORT, log_level="info")


if __name__ == "__main__":
    main()

"""Server state kept in memory (it starts fresh every time the server starts):

- student_access_open: may students sign in? Closed at every start (safe default).
- last_ip: the IP address of the computer each account used last (for "who is online").
"""

import socket

from . import config

student_access_open: bool = False
last_ip: dict[int, str] = {}


def set_student_access(open_: bool) -> None:
    global student_access_open
    student_access_open = open_


def remember_ip(account_id: int, ip: str | None) -> None:
    if ip:
        last_ip[account_id] = ip


def server_url(host: str) -> str:
    """http://<host>, with ":<port>" only when it is not the default port 80."""
    return f"http://{host}" if config.PORT == 80 else f"http://{host}:{config.PORT}"


def lan_addresses() -> list[str]:
    """IPv4 addresses of this PC on the local network (without 127.x.x.x)."""
    try:
        addresses = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []
    return sorted({ip for ip in addresses if not ip.startswith("127.")})

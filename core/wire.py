import socket

from core import settings
from core.exchange import recv_exact
from core.header import read_header
from core.structure import STRUCTS, decode_struct, show_fields


def connect(host, port):
    print(f"\nConnecting to {host}:{port}")
    s = socket.create_connection((host, int(port)), timeout=settings.number("connect_timeout_sec", 100))
    if settings.flag("tcp_nodelay", True):
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    s.settimeout(settings.number("response_timeout_sec", 100))
    return s


def send(s, msg):
    digits = settings.number("length_prefix_digits", 5)
    s.sendall(str(len(msg)).zfill(digits).encode() + msg)


def receive(s, expected_code):
    """Read one message; return (raw bytes, decoded fields) if it has the expected code."""
    head = recv_exact(s, settings.number("length_prefix_digits", 5))
    if not head.isdigit():
        raise RuntimeError(f"Bad length prefix {head!r}")
    resp = recv_exact(s, int(head))
    header = read_header(resp)
    code, err = header["Message Code"], header["Error Code"]
    print(f"\nMessage Code: {code}   Error Code: {err}")
    if code != expected_code:
        if str(code) in STRUCTS:
            show_fields(decode_struct(code, resp)[0])
        raise RuntimeError(f"Expected {expected_code}, received {code} (error {err})")
    return resp, decode_struct(code, resp)[0]


def size_of(struct_name):
    """Byte size of a struct, following nested structs."""
    return sum(size_of(f.ref.partition("|")[0].strip()) if f.type == "nested" else f.size
               for f in STRUCTS[str(struct_name)])


def raw_field(struct_name, buf, field_name):
    """Untouched bytes of a field (for binary values such as the private token)."""
    offset = 0
    for f in STRUCTS[str(struct_name)]:
        if f.name.strip().lower() == field_name.lower():
            return buf[offset:offset + f.size]
        offset += size_of(f.ref.partition("|")[0].strip()) if f.type == "nested" else f.size
    raise KeyError(f"Field '{field_name}' is not in struct {struct_name} on the Structures sheet")
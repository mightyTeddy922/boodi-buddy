"""Jetson↔Arduino 한 줄 규격. 자세한 내용은 docs/통신규격.md."""

MAX_LINE = 56  # Uno 수신 버퍼(64)보다 작게


def checksum(body):
    x = 0
    for b in body.encode("ascii"):
        x ^= b
    return x


def encode(*fields):
    body = ",".join(str(f) for f in fields)
    line = f"{body}*{checksum(body):02X}\n"
    if len(line) > MAX_LINE:
        raise ValueError("줄이 너무 김")
    return line.encode("ascii")


def decode(line):
    """올바르면 필드 리스트, 깨졌으면 None."""
    try:
        text = line.decode("ascii").strip()
        body, _, tail = text.rpartition("*")
        if not body or len(tail) != 2 or int(tail, 16) != checksum(body):
            return None
        return body.split(",")
    except (UnicodeDecodeError, ValueError):
        return None

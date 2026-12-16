"""Compare sequential UIKit/Metal RGB frames in the same scene, without saving images."""
import socket
import struct

import numpy as np

from benchmark import read


def rgb(sock, magic):
    sock.sendall(b"\0\4" + magic)
    size, = struct.unpack(">I", read(sock, 4))
    assert size == 1280 * 720 * 4, (magic, size)
    return np.frombuffer(read(sock, size), np.uint8).reshape(720, 1280, 4)[:, :, :3].astype(np.int16)


with socket.create_connection(("127.0.0.1", 1717), timeout=4) as sock:
    sock.sendall(b"MAA\0")
    assert read(sock, 4) == b"OKAY"
    print("pair,mae,mae_rb_swap,mae_flip_y,mae_UIKit_next,within_8_pct,mae_metal_to_next")
    for i in range(20):
        a = rgb(sock, b"UKIT")
        b = rgb(sock, b"METL")
        c = rgb(sock, b"UKIT")
        err = np.abs(a - b)
        values = (err.mean(), np.abs(a - b[:, :, ::-1]).mean(), np.abs(a - b[::-1]).mean(),
                  np.abs(a - c).mean(), (err.max(axis=2) <= 8).mean() * 100, np.abs(b - c).mean())
        print(i, *(round(float(x), 4) for x in values), sep=",")

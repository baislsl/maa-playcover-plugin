"""Run from the repo root with the strict test plugin and external SCK peer."""
import argparse
import csv
import socket
import struct
import subprocess
import time
from pathlib import Path

import numpy as np


def read(sock, n):
    data = sock.recv(n, socket.MSG_WAITALL)
    if len(data) != n:
        raise EOFError(f"expected {n} bytes, got {len(data)}")
    return data


def capture(sock, mode):
    request = b"\0\4" + mode.encode()
    start = time.perf_counter()
    sock.sendall(request)
    size, = struct.unpack(">I", read(sock, 4))
    assert size in (0, 1280 * 720 * 4), size
    data = read(sock, size) if size else None
    ms = (time.perf_counter() - start) * 1000
    if data is None:
        return ms, None
    # An interior grid excludes the window frame. No image is saved.
    rgb = np.frombuffer(data, np.uint8).reshape(720, 1280, 4)[20::40, 20::40, :3]
    return ms, rgb.copy()


def cpu(pid):
    value = subprocess.check_output(["ps", "-p", str(pid), "-o", "time="], text=True).strip()
    result = 0
    for field in value.split(":"):
        result = result * 60 + float(field)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("pid", type=int)
    parser.add_argument("--modes", nargs="+", default=["UKIT", "METL", "EXTS", "SCK_", "CGL_"])
    parser.add_argument("--rounds", type=int, default=3)
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--hz", type=float, default=0)
    parser.add_argument("--out", default="build/samples.csv")
    args = parser.parse_args()
    assert set(args.modes) <= {"UKIT", "METL", "EXTS", "SCK_", "CGL_", "SCRN", "IDLE"}
    assert args.rounds > 0 and args.frames > 0 and args.hz >= 0
    assert "IDLE" not in args.modes or args.hz > 0
    with socket.create_connection(("127.0.0.1", 1717), timeout=4) as game:
        game.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        game.sendall(b"MAA\0")
        assert read(game, 4) == b"OKAY"
        game.sendall(b"\0\4SIZE")
        assert struct.unpack(">HH", read(game, 4)) == (1280, 720)
        if "EXTS" in args.modes:
            with socket.socket() as server:
                server.bind(("127.0.0.1", 0))
                server.listen(1)
                server.settimeout(8)
                peer = subprocess.Popen(["build/external-sck", str(args.pid), str(server.getsockname()[1])])
                external, _ = server.accept()
                external.settimeout(4)
        rows = []
        for r in range(args.rounds):
            modes = args.modes if r % 2 == 0 else args.modes[::-1]
            for mode in modes:
                sock = external if mode == "EXTS" else game
                if mode != "IDLE":
                    for _ in range(5):
                        capture(sock, mode)
                before = cpu(args.pid)
                extra = cpu(peer.pid) if mode == "EXTS" else 0
                start = time.perf_counter()
                last = None
                samples = []
                for i in range(args.frames):
                    if mode == "IDLE":
                        ms, img = 0, None
                    else:
                        ms, img = capture(sock, mode)
                    # Coarse blank-frame check, not a substitute for comparison with the UI.
                    std = float(img.std(axis=(0, 1)).max()) if img is not None else 0
                    changed = last is not None and img is not None and not np.array_equal(img, last)
                    samples.append((ms, int(img is not None), std, int(changed)))
                    last = img
                    if args.hz:
                        time.sleep(max(0, start + (i + 1) / args.hz - time.perf_counter()))
                elapsed = time.perf_counter() - start
                load = 100 * (cpu(args.pid) - before) / elapsed
                other = 100 * (cpu(peer.pid) - extra) / elapsed if mode == "EXTS" else 0
                for i, sample in enumerate(samples):
                    rows.append((mode, r, i, *sample, elapsed, load, other))
                times = [x[0] for x in samples]
                print(r, mode, "p50/p95", np.round(np.percentile(times, [50, 95]), 2),
                      "valid", sum(x[2] > 10 for x in samples), "fps", round(args.frames / elapsed, 1),
                      "CPU", round(load, 1), round(other, 1), flush=True)
        if "EXTS" in args.modes:
            external.close()
            assert peer.wait(timeout=5) == 0
    with Path(args.out).open("w", newline="") as out:
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow("mode round frame ms received std changed seconds game_cpu peer_cpu".split())
        writer.writerows(rows)


if __name__ == "__main__":
    main()

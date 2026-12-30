"""Measure small local SSE chunks with and without the installed CLI proxy."""

import csv
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time

import httpx

from bench.qwen_writing import elapsed, proxy


class Source(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["content-length"]))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for i in range(4):
            self.wfile.write(f"data: {i}\n\n".encode())
            self.wfile.flush()
            time.sleep(0.12)


def main():
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["rep", "mode", "one_ms", "two_ms", "three_ms", "four_ms"])
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Source) as server,
        TemporaryDirectory() as home,
    ):
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            local = f"http://127.0.0.1:{server.server_port}/responses"
            with proxy(home, "fixture", local) as cli:
                for i in range(3):
                    for mode, url in [("direct", local), ("cli", cli)]:
                        start = time.perf_counter()
                        seen = []
                        with httpx.stream(
                            "POST",
                            url,
                            json={"stream": True},
                            trust_env=False,
                            timeout=5,
                        ) as response:
                            response.raise_for_status()
                            for line in response.iter_lines():
                                if line:
                                    if line != f"data: {len(seen)}":
                                        raise ValueError("Unexpected SSE")
                                    seen.append(elapsed(start))
                        if len(seen) != 4:
                            raise ValueError("Truncated SSE")
                        writer.writerow([i, mode, *seen])
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()

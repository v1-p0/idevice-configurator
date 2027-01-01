# ABOUTME: A local web server with a list of iOS versions and one small file, in the format of ipsw.me and Apple.
# ABOUTME: It remembers the requested ranges, so a test can see that a download continues.
import hashlib
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

CONTENT = bytes(range(256)) * 9000


class FirmwareServer:
    def __init__(self) -> None:
        self.firmwares: list[dict[str, Any]] = []
        self.content = CONTENT
        self.ranges: list[str | None] = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path.startswith("/v4/"):
                    return self.answer(200, json.dumps({"firmwares": outer.firmwares}).encode())
                wanted = self.headers.get("Range")
                outer.ranges.append(wanted)
                start = int(wanted.removeprefix("bytes=").removesuffix("-")) if wanted else 0
                self.answer(206 if wanted else 200, outer.content[start:])

            def answer(self, status: int, body: bytes) -> None:
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: object) -> None:
                del format, args

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True)
        self.thread.start()

    def offer(self, version: str, *, signed: bool = True, url: str = "") -> dict[str, Any]:
        firmware = {
            "version": version,
            "buildid": f"B{version}",
            "signed": signed,
            "filesize": len(CONTENT),
            "url": url or f"{self.address}/ios/{version}.ipsw",
            "sha256sum": hashlib.sha256(CONTENT).hexdigest(),
        }
        self.firmwares.append(firmware)
        return firmware

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

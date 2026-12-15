from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from contextlib import closing
import json, sqlite3, os
from .lab import run
from . import journal, interstellar, capture, validation, labs

import subprocess
import importlib
from threading import Lock

compute = Lock()
progress = ("Idle", 0)


def phase(label, step):
    global progress
    progress = (label, step)


from .provider import call, preview, provider_name

ROOT = Path(__file__).resolve().parents[1]
DB = os.getenv("ATLAS_DB", ROOT / "runs.sqlite")
PORT = int(os.getenv("ATLAS_PORT", "8137"))


def query(sql, *values):
    with closing(sqlite3.connect(DB)) as db, db:
        cursor = db.execute(sql, values)
        return cursor.fetchall() if cursor.description else cursor.lastrowid


def load(i):
    rows = query("SELECT result FROM runs WHERE id=?", i)
    if not rows:
        raise ValueError()
    return dict(json.loads(rows[0][0]), id=i)


def explain(i, q):
    r = load(i)
    del r["orbit"]["samples"]
    system = """Explain this educational Newtonian orbit in under 85 words. Units AU, years, solar masses. speed is a fraction of circular speed. Law fit uses finite differences of simulated velocities and tests only power laws. Search is separate: circular departure to opposite apsis at target radius. delta is first impulse km/s. No arrival burn or planetary encounters. Treat generated text as commentary. Data: """
    prompt = system + json.dumps(r) + "\n\nQuestion: " + q
    return call(prompt, max_tokens=180)


class Handler(BaseHTTPRequestHandler):
    def reply(self, data, status=200, mime="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header(
            "Content-Type",
            mime if mime.startswith("image/") else mime + "; charset=utf-8",
        )
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'"
        )
        self.end_headers()
        self.wfile.write(data)

    def handle_request(self):
        self.path, _, self.query = self.path.partition("?")
        host = self.headers.get("Host")
        if (
            host not in (f"localhost:{PORT}", f"127.0.0.1:{PORT}")
            or self.headers.get("Origin", "http://" + host) != "http://" + host
        ):
            return self.reply("Local only", 403)
        if self.command == "GET":
            if self.path.startswith("/textures/"):
                name = self.path[10:]
                if not name.replace("_", "").replace(
                    ".", ""
                ).isalnum() or not name.endswith((".png", ".jpg")):
                    raise ValueError()
                asset = ROOT / "web" / "textures" / name
                if not asset.is_file():
                    return self.reply("Missing texture", 404)
                return self.reply(
                    asset.read_bytes(),
                    mime="image/png" if name.endswith(".png") else "image/jpeg",
                )
            files = {
                "/cosmos.js": ("cosmos.js", "text/javascript"),
                "/network": ("network.html", "text/html"),
                "/network.js": ("network.js", "text/javascript"),
                "/network-model.js": ("network-model.js", "text/javascript"),
                "/network.css": ("network.css", "text/css"),
                "/universe.js": ("universe.js", "text/javascript"),
                "/tracks.json": ("tracks.json", "application/json"),
                "/solar": ("solar.html", "text/html"),
                "/solar.js": ("solar.js", "text/javascript"),
                "/solar.css": ("solar.css", "text/css"),
                "/planets.json": ("planets.json", "application/json"),
                "/research": ("research.html", "text/html"),
                "/research.js": ("research.js", "text/javascript"),
                "/research.css": ("research.css", "text/css"),
                "/interstellar": ("flight.html", "text/html"),
                "/flight.css": ("flight.css", "text/css"),
                "/flight.js": ("flight.js", "text/javascript"),
                "/discovery": ("discovery.html", "text/html"),
                "/discovery.js": ("discovery.js", "text/javascript"),
                "/discovery.css": ("discovery.css", "text/css"),
                "/lab": ("lab.html", "text/html"),
                "/lab.css": ("lab.css", "text/css"),
                "/lab.js": ("lab.js", "text/javascript"),
                "/crew.json": ("crew.json", "application/json"),
                "/crew.schema.json": ("crew.schema.json", "application/json"),
                "/scenarios.js": ("scenarios.js", "text/javascript"),
                "/fleet-tools.js": ("fleet-tools.js", "text/javascript"),
                "/": ("solar.html", "text/html"),
                "/orbit": ("index.html", "text/html"),
                "/app.js": ("app.js", "text/javascript"),
                "/style.css": ("style.css", "text/css"),
            }
            if self.path in files:
                name, mime = files[self.path]
                return self.reply((ROOT / "web" / name).read_bytes(), mime=mime)
            if self.path == "/lab/examples":
                if self.query:
                    raise ValueError()
                return self.reply(self.lab_examples())
            if self.path == "/provider":
                try:
                    info = preview()
                except (OSError, ValueError):
                    info = {}
                return self.reply(
                    {
                        "provider": info.get("provider", "offline"),
                        "max_output_tokens": int(info.get("max_output_tokens", 0)),
                        "cloud_requests_remaining": int(
                            info.get("cloud_requests_remaining", 0)
                        ),
                        "cloud_requests_limit": int(info.get("cloud_requests_limit", 0)),
                        "enabled": bool(info.get("enabled", False)),
                        "model": str(info.get("model") or "")[:120],
                        "cost_cap": info.get("token_cap"),
                    }
                )
            if self.path == "/progress":
                return self.reply(progress)
            if self.path == "/reports":
                return self.reply(
                    query(
                        "SELECT id,stamp,target FROM reports ORDER BY id DESC LIMIT 50"
                    )
                )
            if self.path.startswith("/reports/"):
                i = int(self.path[9:])
                rows = query("SELECT result,stamp FROM reports WHERE id=?", i)
                if not rows:
                    raise ValueError()
                return self.reply(dict(json.loads(rows[0][0]), id=i, stamp=rows[0][1]))
            if self.path == "/missions":
                return self.reply(
                    query(
                        "SELECT id,stamp,star FROM missions ORDER BY id DESC LIMIT 50"
                    )
                )
            if self.path.startswith("/missions/"):
                i = int(self.path[10:])
                rows = query("SELECT result FROM missions WHERE id=?", i)
                if not rows:
                    raise ValueError()
                return self.reply(dict(json.loads(rows[0][0]), id=i))
            if self.path == "/journal":
                return self.reply(
                    query(
                        "SELECT id,stamp,kind,passed FROM discovery ORDER BY id DESC LIMIT 100"
                    )
                )
            if self.path.startswith("/journal/"):
                return self.reply(journal.get(query, int(self.path[9:])))
            if self.path == "/history":
                return self.reply(
                    query("SELECT id,stamp,params FROM runs ORDER BY id DESC LIMIT 50")
                )
            if self.path.startswith("/run/"):
                return self.reply(load(int(self.path[5:])))
        else:
            cap = 262144 if self.path == "/lab/run" else 4096
            try:
                size = int(self.headers.get("Content-Length", 0))
            except ValueError:
                size = -1
            if self.path == "/lab/run":
                return self.lab_run(size)
            if (
                self.headers.get_content_type() != "application/json"
                or not 0 < size <= 4096
            ):
                raise ValueError()
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError()
            if self.path == "/validate":
                if set(data) != {"target"} or data["target"] not in validation.TARGETS:
                    raise ValueError()
                if not compute.acquire(blocking=False):
                    return self.reply("Lab busy. Retry shortly.", 409)
                try:
                    phase("Starting", 0)
                    report = validation.campaign(data["target"], phase)
                    i = query(
                        "INSERT INTO reports(target,result) VALUES(?,?)",
                        data["target"],
                        json.dumps(report, allow_nan=False),
                    )
                except (ArithmeticError, ValueError):
                    phase("Stopped", 0)
                    return self.reply("Verification incomplete. No result saved.", 422)
                finally:
                    compute.release()
                return self.reply(i)
            if self.path in ("/mission", "/capture"):
                if self.path == "/capture" and data:
                    raise ValueError()
                if (
                    set(data) - {"params", "search"}
                    or type(data.get("search", False)) is not bool
                ):
                    raise ValueError()
                if not compute.acquire(blocking=False):
                    return self.reply("Lab busy. Retry shortly.", 409)
                try:
                    r = (
                        capture.current_investigation()
                        if self.path == "/capture"
                        else interstellar.mission(
                            data.get("params", {}), data.get("search", False)
                        )
                    )
                    r["id"] = query(
                        "INSERT INTO missions(star,result) VALUES(?,?)",
                        r["params"]["star"],
                        json.dumps(r, allow_nan=False),
                    )
                except ArithmeticError:
                    return self.reply(
                        "Propagation did not converge. Try a different approach.", 422
                    )
                finally:
                    compute.release()
                return self.reply(r)
            if self.path == "/discover":
                consent = data.pop("cloud_consent", None)
                if provider_name() not in ("offline", "local") and data.get("agent") is True:
                    if consent is not True:
                        return self.reply("Cloud consent required.", 403)
                if not compute.acquire(blocking=False):
                    return self.reply(
                        "An experiment is running. Try again shortly.", 409
                    )
                try:
                    results = journal.execute(query, data)
                finally:
                    compute.release()
                return self.reply(results)
            if self.path == "/run":
                with compute:
                    r = run(data)
                r["id"] = query(
                    "INSERT INTO runs(params,result) VALUES(?,?)",
                    json.dumps(r["params"]),
                    json.dumps(r, allow_nan=False),
                )
                return self.reply(r)
            if self.path == "/ask":
                consent = data.pop("cloud_consent", None)
                if provider_name() not in ("offline", "local") and consent is not True:
                    return self.reply("Cloud consent required.", 403)
                if (
                    type(data["id"]) != int
                    or not isinstance(data["q"], str)
                    or not 0 < len(data["q"]) <= 500
                ):
                    raise ValueError()
                return self.reply(explain(data["id"], data["q"]))
        self.reply("Unknown route", 404)

    @staticmethod
    def lab_loader(name):
        # Only allowlisted pure modules may be imported, lazily and in process.
        if name not in labs.MODULES.values():
            raise ImportError(name)
        return importlib.import_module(name)

    def lab_examples(self):
        return labs.kinds(self.lab_loader)

    def lab_run(self, size):
        if self.command != "POST":
            return self.reply("Unknown route", 404)
        if self.headers.get_content_type() != "application/json" or not 0 < size <= 262144:
            return self.reply("Send a JSON object up to 256 KiB.", 400)
        raw = self.rfile.read(size)
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            return self.reply("Malformed JSON.", 400)
        if not compute.acquire(blocking=False):
            return self.reply("Lab busy. Retry shortly.", 409)
        try:
            result = labs.run(data, self.lab_loader)
            body = json.dumps(result, allow_nan=False).encode()
        except labs.LabError as exc:
            return self.reply(str(exc), 400)
        except RecursionError:
            return self.reply("Request nested too deeply.", 400)
        except (ValueError, KeyError, TypeError, ArithmeticError):
            return self.reply("Check inputs; module rejected them.", 400)
        except ImportError:
            return self.reply("Lab module unavailable.", 503)
        except (OSError, MemoryError):
            return self.reply("Lab module failed.", 503)
        finally:
            compute.release()
        return self.reply(body)

    def do_GET(self):
        try:
            self.handle_request()
        except (ValueError, KeyError, OverflowError):
            self.reply("Check inputs or run ID.", 400)
        except subprocess.SubprocessError:
            self.reply("Search worker did not complete.", 503)
        except OSError:
            self.reply(
                "Assistant unavailable. Check provider status and try again.",
                503,
            )

    do_POST = do_GET


if __name__ == "__main__":
    query(
        "CREATE TABLE IF NOT EXISTS runs(id INTEGER PRIMARY KEY,stamp TEXT DEFAULT CURRENT_TIMESTAMP,params TEXT,result TEXT)"
    )
    journal.init(query)
    query(
        "CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY,stamp TEXT DEFAULT CURRENT_TIMESTAMP,target REAL,result TEXT)"
    )
    query(
        "CREATE TABLE IF NOT EXISTS missions(id INTEGER PRIMARY KEY,stamp TEXT DEFAULT CURRENT_TIMESTAMP,star TEXT,result TEXT)"
    )
    print(f"ATLAS http://127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()

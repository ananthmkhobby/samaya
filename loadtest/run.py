#!/usr/bin/env python3
"""Dependency-free load test (stdlib only). Local/staging only: it needs sessions from `manage.py loadtest_sessions`.

  python manage.py loadtest_sessions --out sessions.json --count 50
  python loadtest/run.py --base http://127.0.0.1:8001 --sessions sessions.json --seconds 60

Targets (REQUIREMENTS §19): p95 common reads < 2000 ms, draft saves < 1000 ms, 0 server errors, 50 concurrent users.
"""
import argparse
import datetime
import http.client
import json
import random
import secrets
import statistics
import threading
import time
import urllib.parse

lock = threading.Lock()
lat: dict[str, list[float]] = {}
errors: dict[str, int] = {}


def rec(name, ms, status):
    with lock:
        lat.setdefault(name, []).append(ms)
        if status >= 400 and not (name.endswith("*") and status in (409,)):
            errors[f"{name} {status}"] = errors.get(f"{name} {status}", 0) + 1


class User(threading.Thread):
    def __init__(self, args, row, stop):
        super().__init__(daemon=True)
        self.a, self.row, self.stop = args, row, stop
        u = urllib.parse.urlparse(args.base)
        self.conn = http.client.HTTPConnection(u.hostname, u.port, timeout=30)
        self.csrf = secrets.token_hex(32)
        self.hdr = {"Cookie": f"samaya_sid={row['session']}; csrftoken={self.csrf}", "X-CSRFToken": self.csrf, "Content-Type": "application/json"}

    def call(self, name, method, path, body=None, extra=None):
        h = dict(self.hdr, **(extra or {}))
        t = time.perf_counter()
        try:
            self.conn.request(method, path, json.dumps(body) if body is not None else None, h)
            r = self.conn.getresponse()
            data = r.read()
            status = r.status
        except Exception:
            self.conn.close()
            status, data = 599, b"{}"
        rec(name, (time.perf_counter() - t) * 1000, status)
        try:
            return status, json.loads(data or b"{}")
        except ValueError:
            return status, {}

    def run(self):
        today = datetime.date.today()
        week = (today - datetime.timedelta(days=today.weekday())).isoformat()
        mgr = self.row["manager"]
        task = None
        if not mgr:
            _s, projects = self.call("GET /projects", "GET", "/api/v1/projects/")
            if projects.get("results"):
                _s, tasks = self.call("GET /projects/tasks", "GET", f"/api/v1/projects/{projects['results'][0]['id']}/tasks/")
                task = tasks[0]["id"] if tasks else None
        sheet = None
        while not self.stop.is_set():
            time.sleep(random.uniform(0.5, 1.5))
            if mgr:
                pick = random.choice(["a", "e", "r", "m"])
                if pick == "a":
                    self.call("GET /approvals", "GET", "/api/v1/approvals/")
                elif pick == "e":
                    self.call("GET /employees", "GET", "/api/v1/employees/")
                elif pick == "r":
                    self.call("GET /reports/effort", "GET", f"/api/v1/reports/effort/?from={week}&to={week}&group_by=employee&basis=approved,submitted")
                else:
                    self.call("GET /auth/me", "GET", "/api/v1/auth/me/")
                continue
            if sheet is None:
                _s, sheet = self.call("POST /timesheets", "POST", "/api/v1/timesheets/", {"week_start": week})
                continue
            if random.random() < 0.5 and task:
                entries = [{"work_date": (datetime.date.fromisoformat(week) + datetime.timedelta(days=d)).isoformat(), "task_id": task,
                            "minutes": random.choice([240, 360, 480])} for d in range(5)]
                s, out = self.call("PUT draft save", "PUT", f"/api/v1/timesheets/{sheet['id']}/entries/",
                                   {"expected_revision": sheet["revision"], "entries": entries})
                if s == 200:
                    sheet = out
            else:
                s, out = self.call("GET /timesheets/{id}", "GET", f"/api/v1/timesheets/{sheet['id']}/")
                if s == 200:
                    sheet["revision"] = out["revision"]


def pct(xs, p):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * p))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", required=True)
    ap.add_argument("--sessions", required=True)
    ap.add_argument("--seconds", type=int, default=60)
    a = ap.parse_args()
    rows = json.load(open(a.sessions))
    stop = threading.Event()
    users = [User(a, r, stop) for r in rows]
    t0 = time.time()
    [u.start() for u in users]
    time.sleep(a.seconds)
    stop.set()
    [u.join(5) for u in users]
    total = sum(len(v) for v in lat.values())
    print(f"{len(users)} concurrent users, {a.seconds}s, {total} requests, {total / (time.time() - t0):.1f} req/s")
    print(f"{'endpoint':28} {'n':>6} {'p50':>7} {'p95':>7} {'p99':>7} {'max':>7}  (ms)")
    for k, v in sorted(lat.items()):
        print(f"{k:28} {len(v):>6} {statistics.median(v):>7.0f} {pct(v, .95):>7.0f} {pct(v, .99):>7.0f} {max(v):>7.0f}")
    print("errors:", errors or "none")
    reads = [x for k, v in lat.items() if k.startswith("GET") for x in v]
    saves = lat.get("PUT draft save", [])
    ok = (not reads or pct(reads, .95) < 2000) and (not saves or pct(saves, .95) < 1000) and not any(k.split()[-1].startswith("5") for k in errors)
    print("TARGETS:", "MET" if ok else "NOT MET", "(reads p95<2000ms, saves p95<1000ms, no 5xx)")
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()

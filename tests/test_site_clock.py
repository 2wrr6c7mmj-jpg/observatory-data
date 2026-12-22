"""tools/site_clock.sh：サイトの /api/status に upkeep 2 以上の印がある時だけ短い間隔で背景更新を進め、
印がない・読めない時は旧来の間隔（LEGACY_EVERY・LEGACY_STEPS）に戻して警告を出す。
手元の HTTP サーバーをサイトの代わりにし、間隔を秒に縮めて数える。標準ライブラリと bash・curl だけ。"""
import json
import os
import shutil
import subprocess
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Site:
    """A fake site: /api/status answers `status` (a dict, or an HTTP code), /api/maintenance answers idle."""

    def __init__(self, status):
        self.status = status
        self.maintenance = 0
        self.status_reads = 0
        self.dispatches = []          # (path, Authorization, body) of POSTs (the GitHub API's workflow_dispatch)
        self.dispatch_code = 204
        self.health_reads = 0
        self.up_file = None
        site = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n).decode() if n else ""
                site.dispatches.append((self.path, self.headers.get("Authorization"), body))
                self.send_response(site.dispatch_code)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def do_GET(self):
                if self.path == "/health":   # the model server (tools/model_alive.sh): up once `up_file` exists
                    site.health_reads += 1
                    up = site.up_file is not None and Path(site.up_file).exists()
                    return self.reply(200 if up else 503, {"status": "ok" if up else "loading"})
                if self.path == "/api/status":
                    site.status_reads += 1
                    if isinstance(site.status, int):
                        return self.reply(site.status, {"error": "unavailable"})
                    return self.reply(200, site.status)
                if self.path == "/api/maintenance":
                    site.maintenance += 1
                    return self.reply(200, {"task": "idle"})
                self.reply(404, {})

            def reply(self, code, body):
                data = json.dumps(body, separators=(",", ":")).encode()  # as the site answers (site_upkeep.sh reads "task":"…")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = "http://127.0.0.1:%d" % self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class ClockRun:
    """Runs tools/site_clock.sh against a fake site (and a fake GitHub API: the same server)."""

    def run_clock(self, status, seconds=7, extra=None, site=None):
        site = site or Site(status)
        try:
            env = {k: v for k, v in os.environ.items()
                   if not k.startswith(("UPKEEP_", "PUSH_TOKEN", "JSO_", "NK_", "GITHUB_"))}
            env.update(SITE=site.url, RUN_SECONDS=str(seconds), UPKEEP_EVERY="2", LEGACY_EVERY="3600",
                       TICK="1", TRANSLATE_EVERY="99999", MODEL="none",
                       NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
            env.update(extra or {})
            out = subprocess.run(["bash", str(ROOT / "tools/site_clock.sh")], env=env, cwd=ROOT,
                                 capture_output=True, text=True, timeout=60)
            return site, out
        finally:
            site.close()


@unittest.skipUnless(shutil.which("bash") and shutil.which("curl"), "bash and curl are needed")
class SiteClockPace(ClockRun, unittest.TestCase):
    def test_marked_site_is_stepped_at_the_short_interval(self):
        site, out = self.run_clock({"upkeep": 2, "lastRunAt": None})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertGreaterEqual(site.maintenance, 3)
        self.assertEqual(site.maintenance, site.status_reads)
        self.assertNotIn("::warning", out.stdout)

    def test_site_without_the_mark_falls_back_to_the_old_pace(self):
        site, out = self.run_clock({"lastRunAt": None})
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(site.maintenance, 1)          # one round, then LEGACY_EVERY later
        self.assertGreaterEqual(site.status_reads, 3)  # the mark is read before each round
        self.assertIn("::warning title=site clock::", out.stdout)

    def test_unreadable_status_falls_back_to_the_old_pace(self):
        for status in (503, {"upkeep": "2"}, {"upkeep": True}):
            site, out = self.run_clock(status, seconds=4)
            self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
            self.assertEqual(site.maintenance, 1, status)
            self.assertIn("::warning title=site clock::", out.stdout)



class StartsWithToken(ClockRun):
    """Runs the clock with a push token, so that it starts workflows (workflow_dispatch on main)."""

    def run_with_token(self, seconds, every=1800, code=204, notam_due="99999999", **env):
        import tempfile
        site = Site({"upkeep": 2, "lastRunAt": None})
        site.dispatch_code = code
        with tempfile.TemporaryDirectory() as d:
            tok = Path(d) / "push"
            tok.write_text("t0ken")
            extra = dict(PUSH_TOKEN_FILE=str(tok), GITHUB_REPOSITORY="o/r", GITHUB_API_URL=site.url,
                         JSO_DAY_EVERY=str(every), JSO_NIGHT_EVERY=str(every), NOTAM_DUE=notam_due)
            extra.update(env)
            return self.run_clock(None, seconds=seconds, extra=extra, site=site)

    @staticmethod
    def starts(site, workflow):
        """The dispatches of one workflow: [(Authorization, body)]."""
        path = "/repos/o/r/actions/workflows/%s/dispatches" % workflow
        return [(a, b) for p, a, b in site.dispatches if p == path]


@unittest.skipUnless(shutil.which("bash") and shutil.which("curl"), "bash and curl are needed")
class SiteClockStartsJso(StartsWithToken, unittest.TestCase):
    """jso-update.yml is started from the clock (workflow_dispatch on main), at the start and then every JSO_*_EVERY."""

    def test_started_at_once_and_then_at_the_interval(self):
        site, out = self.run_with_token(seconds=7, every=3)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        jso = self.starts(site, "jso-update.yml")
        self.assertIn(len(jso), (2, 3), site.dispatches)      # t=0, 3, (6)
        self.assertEqual({a for _, a, _ in site.dispatches}, {"Bearer t0ken"})
        self.assertEqual({json.loads(b)["ref"] for _, _, b in site.dispatches}, {"main"})
        self.assertIn("jso-update started %d" % len(jso), out.stdout)
        self.assertNotIn("t0ken", out.stdout + out.stderr)

    def test_long_interval_starts_once(self):
        site, out = self.run_with_token(seconds=4, every=1800)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(len(self.starts(site, "jso-update.yml")), 1)

    def test_refused_start_is_a_warning_not_a_failure(self):
        site, out = self.run_with_token(seconds=3, every=1800, code=403)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("jso-update.yml を起動できなかった（HTTP 403）", out.stdout)

    def test_overdue_notices_start_notam_military_once_per_check(self):
        # NOTAM_DUE=0: always overdue; NOTAM_CHECK (15 min) keeps it to one start in a short run
        site, out = self.run_with_token(seconds=4, every=1800, notam_due="0")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        paths = [p for p, _, _ in site.dispatches]
        self.assertEqual(paths.count("/repos/o/r/actions/workflows/notam-military.yml/dispatches"), 1, paths)
        self.assertIn("started notam-military.yml", out.stdout)

    def test_without_a_token_nothing_is_started(self):
        site, out = self.run_clock({"upkeep": 2, "lastRunAt": None}, seconds=3)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(site.dispatches, [])


@unittest.skipUnless(shutil.which("bash") and shutil.which("curl"), "bash and curl are needed")
class SiteClockStartsNk(StartsWithToken, unittest.TestCase):
    """nk-update.yml (the intake of the North Korean launch record) is started from the clock (workflow_dispatch on
    main), at the start and then every NK_EVERY (an hour unless set)."""

    def test_started_at_once_and_then_at_the_interval(self):
        site, out = self.run_with_token(seconds=7, NK_EVERY="3")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        nk = self.starts(site, "nk-update.yml")
        self.assertIn(len(nk), (2, 3), site.dispatches)       # t=0, 3, (6)
        self.assertEqual({a for a, _ in nk}, {"Bearer t0ken"})
        self.assertEqual({json.loads(b)["ref"] for _, b in nk}, {"main"})
        self.assertIn("nk-update started %d" % len(nk), out.stdout)
        self.assertEqual(len(self.starts(site, "jso-update.yml")), 1)    # the other starts keep their own pace
        self.assertNotIn("t0ken", out.stdout + out.stderr)

    def test_hourly_unless_set(self):
        site, out = self.run_with_token(seconds=4)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(len(self.starts(site, "nk-update.yml")), 1)     # at the start, then an hour later
        self.assertIn("nk-update started 1", out.stdout)
        text = (ROOT / "tools/site_clock.sh").read_text(encoding="utf-8")
        self.assertIn("NK_EVERY=${NK_EVERY:-3600}", text)

    def test_refused_start_is_a_warning_not_a_failure(self):
        site, out = self.run_with_token(seconds=3, code=403)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)   # the clock goes on (and hands over)
        self.assertIn("::warning title=site clock::nk-update.yml を起動できなかった（HTTP 403）", out.stdout)
        self.assertIn("nk-update started 0", out.stdout)
        self.assertGreaterEqual(site.maintenance, 1)

    def test_without_a_token_it_is_not_started(self):
        site, out = self.run_clock({"upkeep": 2, "lastRunAt": None}, seconds=3)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(site.dispatches, [])
        self.assertIn("nk-update started 0", out.stdout)


FAKE_DOCKER = """#!/usr/bin/env bash
# A stand-in for docker: records each call; `start` and `restart` make the server answer (touch UP_FILE) unless
# START_RC is set or START_UP=0. STATUS: the container's state (exited unless given).
echo "$*" >> "$CALLS"
case $1 in
  inspect) echo "status=${STATUS:-exited} exit=137 oom=true error= finished=2026-12-15T17:53:49Z" ;;
  logs) echo "srv  update_slots: all slots are idle"; [ -n "${LONG_LINE:-}" ] && printf '%s\\n' "$LONG_LINE"; echo "Killed" ;;
  start|restart) [ -n "${START_RC:-}" ] && exit "$START_RC"; [ "${START_UP:-1}" = 1 ] && touch "$UP_FILE"; echo llama ;;
esac
"""


class FakeModel:
    """A fake site whose /health is the model server's, and a fake docker in a temporary directory."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.docker = d / "docker"
        self.docker.write_text(FAKE_DOCKER)
        self.docker.chmod(0o755)
        self.calls = d / "calls"
        self.calls.write_text("")
        self.up = d / "up"

    def tearDown(self):
        self.tmp.cleanup()

    def env(self, site, **extra):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith(("UPKEEP_", "PUSH_TOKEN", "JSO_", "NK_", "GITHUB_", "START_"))}
        env.update(DOCKER=str(self.docker), CALLS=str(self.calls), UP_FILE=str(self.up), MODEL_URL=site.url,
                   MODEL_WAIT="3", MODEL_POLL="1", NO_PROXY="127.0.0.1,localhost", no_proxy="127.0.0.1,localhost")
        env.update(extra)
        return env

    def docker_calls(self):
        return [line.split()[0] for line in self.calls.read_text().splitlines()]


@unittest.skipUnless(shutil.which("bash") and shutil.which("curl"), "bash and curl are needed")
class ModelAlive(FakeModel, unittest.TestCase):
    """tools/model_alive.sh: 0 when the server answers, else the container's state and output, and `docker start`."""

    def run_alive(self, *args, **extra):
        site = Site({})
        site.up_file = str(self.up)
        try:
            out = subprocess.run(["bash", str(ROOT / "tools/model_alive.sh"), *args], env=self.env(site, **extra),
                                 cwd=ROOT, capture_output=True, text=True, timeout=60)
            return site, out
        finally:
            site.close()

    def test_answering_server_is_left_alone(self):
        self.up.touch()
        _, out = self.run_alive("--restart")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.docker_calls(), [])
        self.assertEqual(out.stdout, "")

    def test_stopped_server_is_reported_with_how_it_ended(self):
        _, out = self.run_alive()
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("::warning title=llama::モデルのサーバが応答しない（status=exited exit=137 oom=true", out.stdout)
        self.assertIn("llama: Killed", out.stdout)
        self.assertEqual(self.docker_calls(), ["inspect", "logs"])   # no restart without --restart

    def test_output_lines_are_cut_by_characters(self):
        _, out = self.run_alive(LONG_LINE="訳" * 400)
        line = [x for x in out.stdout.splitlines() if x.startswith("llama: 訳")][0]
        self.assertEqual(line, "llama: " + "訳" * 300)   # whole characters, no broken bytes

    def test_running_but_silent_server_is_restarted(self):
        _, out = self.run_alive("--restart", STATUS="running")
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertEqual(self.docker_calls(), ["inspect", "logs", "restart"])
        self.assertIn("docker restart", out.stdout)

    def test_stopped_server_is_started_again(self):
        site, out = self.run_alive("--restart")
        self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
        self.assertEqual(self.docker_calls(), ["inspect", "logs", "start"])
        self.assertIn("::notice title=llama::モデルのサーバを起こし直した（docker start", out.stdout)
        self.assertGreaterEqual(site.health_reads, 2)

    def test_failed_start_and_a_server_that_stays_down(self):
        _, out = self.run_alive("--restart", START_RC="1")
        self.assertEqual(out.returncode, 3, out.stdout + out.stderr)
        self.assertIn("docker start llama に失敗した", out.stdout)
        self.calls.write_text("")
        _, out = self.run_alive("--restart", START_UP="0")
        self.assertEqual(out.returncode, 3, out.stdout + out.stderr)
        self.assertIn("3 秒たっても応答しない", out.stdout)


@unittest.skipUnless(shutil.which("bash") and shutil.which("curl"), "bash and curl are needed")
class SiteClockRestartsTheModel(FakeModel, ClockRun, unittest.TestCase):
    """The clock checks the model server before each translation and brings it back; when it cannot, the rest of the
    run goes without the translation and stays green (so it hands over to the next run)."""

    def run_clock_with_model(self, seconds=6, quick=True, **extra):
        import tempfile
        site = Site({"upkeep": 2, "lastRunAt": None})
        site.up_file = str(self.up)
        with tempfile.TemporaryDirectory() as d:
            tok = Path(d) / "upkeep"
            tok.write_text("t0ken")
            if quick:   # the translation right after each upkeep round needs the upkeep token
                extra["UPKEEP_TOKEN_FILE"] = str(tok)
            env = self.env(site, MODEL_SERVER="success", MODEL_WAIT="1", **extra)
            return self.run_clock(None, seconds=seconds, extra=env, site=site)

    def test_a_server_that_cannot_be_brought_back_ends_the_translation_not_the_run(self):
        # the hourly translation is due every 2 s and one failure would end the run red (MAX_STREAK=1)
        site, out = self.run_clock_with_model(START_UP="0", TRANSLATE_EVERY="2", TRANSLATE_MINUTES="0",
                                              TRANSLATE_MARGIN="0", MAX_STREAK="1")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.docker_calls().count("start"), 1)          # given up after one restart that did not answer
        self.assertIn("モデルのサーバを取り戻せない（起こし直し 1 回）", out.stdout)
        self.assertIn("model server lost after 1 restarts", out.stdout)
        self.assertNotIn("::error", out.stdout)
        self.assertGreaterEqual(site.maintenance, 2)                     # the upkeep goes on

    def test_the_hourly_translation_also_gives_up_without_turning_the_run_red(self):
        # without the upkeep token only the hourly translation runs (審査 #272: this path had no test of its own)
        site, out = self.run_clock_with_model(quick=False, START_UP="0", TRANSLATE_EVERY="2", TRANSLATE_MINUTES="0",
                                              TRANSLATE_MARGIN="0", MAX_STREAK="1")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(self.docker_calls().count("start"), 1)
        self.assertIn("model server lost after 1 restarts", out.stdout)
        self.assertNotIn("翻訳または公開に失敗", out.stdout)

    def test_a_server_brought_back_is_counted(self):
        site, out = self.run_clock_with_model(START_UP="1", seconds=4)
        self.assertEqual(self.docker_calls().count("start"), 1, out.stdout + out.stderr)
        self.assertIn("モデルのサーバを起こし直した", out.stdout)
        self.assertIn("model server restarted 1", out.stdout)

    def test_without_the_model_step_nothing_is_checked(self):
        site, out = self.run_clock({"upkeep": 2, "lastRunAt": None}, seconds=4)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(site.health_reads, 0)
        self.assertNotIn("model server", out.stdout)


if __name__ == "__main__":
    unittest.main()

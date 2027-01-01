import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest


SCRIPT = Path(__file__).with_name("install.sh")


class InstallTest(unittest.TestCase):
    def run_install(self, *, arch="mipsel-3.4_kn", channel="stable", installed="",
                    version="2.22.0+r10", corrupt=False, missing_index=False,
                    bad_filename=False, newer_installed=False, update_error=False,
                    install_error=False, unchanged=False):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            suffix = arch.removesuffix("_kn").removesuffix("-kn")
            filename = f"awg-manager_{version}_{suffix}-kn.ipk"
            payload = b"release IPK"
            checksum = hashlib.sha256(payload).hexdigest()
            index = (
                f"Package: awg-manager\nVersion: {version}\n"
                f"Filename: {'../' if bad_filename else ''}{filename}\n"
                f"SHA256sum: {checksum}\n\n"
            )
            requests = []

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    requests.append(self.path)
                    if self.path == f"/{channel}/Packages-{suffix}.gz" and not missing_index:
                        body = gzip.compress(index.encode())
                    elif self.path == f"/{channel}/{filename}":
                        body = b"corrupt" if corrupt else payload
                    else:
                        self.send_error(404)
                        return
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, *_):
                    pass

            server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            state = root / "installed"
            state.write_text(installed)
            commands = root / "commands"
            opkg = root / "opkg"
            opkg.write_text('''#!/bin/sh
echo "$*" >> "$TEST_COMMANDS"
case "$1" in
    print-architecture) printf 'arch all 100\\narch %s 200\\n' "$TEST_ARCH" ;;
    list-installed)
        v=$(cat "$TEST_STATE")
        [ -z "$v" ] || echo "awg-manager - $v"
        ;;
    compare-versions) [ "$TEST_NEWER" = 1 ] ;;
    update) exit "$TEST_UPDATE_ERROR" ;;
    install)
        [ -f "$2" ] || exit 9
        [ "$TEST_INSTALL_ERROR" = 0 ] || exit 7
        [ "$TEST_UNCHANGED" = 1 ] || echo "$TEST_VERSION" > "$TEST_STATE"
        ;;
    *) exit 8 ;;
esac
''')
            opkg.chmod(0o755)
            env = dict(os.environ, PATH=f"{root}:{os.environ['PATH']}",
                       AWG_RELEASE_BASE_URL=f"http://127.0.0.1:{server.server_port}/{channel}",
                       AWG_UPDATE_CHANNEL=channel, TMPDIR=str(root),
                       TEST_ARCH=arch, TEST_STATE=str(state), TEST_COMMANDS=str(commands),
                       TEST_VERSION=version, TEST_NEWER=str(int(newer_installed)),
                       TEST_UPDATE_ERROR=str(int(update_error)),
                       TEST_INSTALL_ERROR=str(int(install_error)),
                       TEST_UNCHANGED=str(int(unchanged)))
            functions = SCRIPT.read_text().split("# --- Main ---")[0]
            try:
                result = subprocess.run(["sh", "-c", functions + "\ndetect_arch\ninstall_awg_manager\n"],
                                        env=env, text=True, capture_output=True, timeout=15)
            finally:
                server.shutdown()
                server.server_close()
                thread.join()
            return (result, requests, commands.read_text().splitlines(), state.read_text().strip(),
                    list(root.glob("awg-manager-install.*")))

    def test_installs_exact_release_for_each_architecture_and_channel(self):
        for arch in ("mipsel-3.4_kn", "mips-3.4_kn", "aarch64-3.10_kn", "aarch64-3.10"):
            for channel in ("stable", "develop"):
                with self.subTest(arch=arch, channel=channel):
                    result, requests, commands, installed, temporary = self.run_install(arch=arch, channel=channel)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(installed, "2.22.0+r10")
                    self.assertEqual(len(requests), 2)
                    self.assertTrue(requests[0].startswith(f"/{channel}/Packages-"))
                    self.assertTrue(requests[1].endswith("-kn.ipk"))
                    self.assertTrue(any(c.startswith("install /") for c in commands))
                    self.assertNotIn("install awg-manager", commands)
                    self.assertEqual(temporary, [])

    def test_updates_numeric_revision(self):
        result, _, commands, installed, _ = self.run_install(installed="2.22.0+r9")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(installed, "2.22.0+r10")
        self.assertIn("compare-versions 2.22.0+r9 >= 2.22.0+r10", commands)

    def test_same_or_newer_installed_version_is_kept(self):
        for installed in ("2.22.0+r10", "2.23.0+r1"):
            with self.subTest(installed=installed):
                result, requests, commands, after, temporary = self.run_install(
                    installed=installed, newer_installed=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual(after, installed)
                self.assertFalse(any(c.startswith("install ") for c in commands))
                self.assertEqual(len(requests), 1)
                self.assertEqual(temporary, [])

    def test_bad_release_is_not_installed(self):
        for options in ({"corrupt": True}, {"missing_index": True}, {"bad_filename": True}):
            with self.subTest(options=options):
                result, _, commands, installed, temporary = self.run_install(**options)
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(any(c.startswith("install ") for c in commands))
                self.assertEqual(installed, "")
                self.assertEqual(temporary, [])

    def test_dependency_index_failure_does_not_prevent_local_install(self):
        result, _, _, installed, _ = self.run_install(update_error=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(installed, "2.22.0+r10")

    def test_failed_or_ignored_install_is_not_reported_as_success(self):
        for options in ({"install_error": True}, {"unchanged": True}):
            with self.subTest(options=options):
                result, _, _, _, temporary = self.run_install(installed="2.22.0+r9", **options)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(temporary, [])

    def test_default_release_urls(self):
        functions = SCRIPT.read_text().split("# --- Main ---")[0]
        for channel, suffix in (("stable", "latest/download"), ("develop", "download/latest"), (None, "download/latest")):
            with self.subTest(channel=channel):
                env = dict(os.environ)
                env.pop("AWG_UPDATE_CHANNEL", None)
                if channel is not None:
                    env["AWG_UPDATE_CHANNEL"] = channel
                env.pop("AWG_RELEASE_BASE_URL", None)
                result = subprocess.run(["sh", "-c", functions + '\nselect_release\nprintf "%s" "$RELEASE_BASE"'],
                                        env=env, text=True, capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, f"https://github.com/miuirussia/awg-manager/releases/{suffix}")


if __name__ == "__main__":
    unittest.main()

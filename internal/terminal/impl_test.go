package terminal

import (
	"context"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/hoaxisr/awg-manager/internal/logging"
)

type nopLogger struct{}

func (nopLogger) AppLog(logging.Level, string, string, string, string, string) {}

func terminalTestEnv(t *testing.T) string {
	t.Helper()
	dir := t.TempDir()
	t.Setenv("PATH", dir)
	previous := loginCandidates
	loginCandidates = []string{filepath.Join(dir, "login")}
	t.Cleanup(func() { loginCandidates = previous })
	return dir
}

func writeExecutable(t *testing.T, path, script string) {
	t.Helper()
	if err := os.WriteFile(path, []byte("#!/bin/sh\n"+script+"\n"), 0o755); err != nil {
		t.Fatal(err)
	}
}

func TestIsInstalledRequiresLogin(t *testing.T) {
	dir := terminalTestEnv(t)
	writeExecutable(t, filepath.Join(dir, "ttyd"), "exit 0")
	m := New(nopLogger{})
	if m.IsInstalled(context.Background()) {
		t.Fatal("terminal must not be ready when ttyd is installed but login is missing")
	}
	writeExecutable(t, filepath.Join(dir, "login"), "exit 0")
	if !m.IsInstalled(context.Background()) {
		t.Fatal("terminal should be ready when ttyd and login are installed")
	}
	if err := os.Remove(filepath.Join(dir, "ttyd")); err != nil {
		t.Fatal(err)
	}
	if m.IsInstalled(context.Background()) {
		t.Fatal("terminal must not be ready when ttyd is missing")
	}
}

func TestStartRejectsMissingLogin(t *testing.T) {
	dir := terminalTestEnv(t)
	// An attempted ttyd launch would fail immediately instead of opening a port.
	writeExecutable(t, filepath.Join(dir, "ttyd"), "echo ttyd-must-not-start >&2; exit 1")
	m := New(nopLogger{})
	port, err := m.Start(context.Background())
	if err == nil || !strings.Contains(err.Error(), "opkg install shadow-login") {
		t.Fatalf("Start() = (%d, %v), want an actionable missing-login error", port, err)
	}
	if port != 0 || m.IsRunning() || m.Port() != 0 {
		t.Fatal("failed startup must not leave a running terminal")
	}
}

func TestResolveLoginBinary(t *testing.T) {
	dir := terminalTestEnv(t)
	missing := filepath.Join(dir, "missing")
	nonExecutable := filepath.Join(dir, "non-executable")
	if err := os.WriteFile(nonExecutable, []byte("login"), 0o644); err != nil {
		t.Fatal(err)
	}
	brokenLink := filepath.Join(dir, "broken-link")
	if err := os.Symlink(missing, brokenLink); err != nil {
		t.Fatal(err)
	}
	loginCandidates = []string{missing, nonExecutable, brokenLink, loginBinary}
	if path, err := resolveLoginBinary(); path != "" || !errors.Is(err, exec.ErrNotFound) {
		t.Fatalf("resolveLoginBinary() = (%q, %v), want no path and ErrNotFound", path, err)
	}
	loginPath := filepath.Join(dir, "login")
	writeExecutable(t, loginPath, "exit 0")
	if path, err := resolveLoginBinary(); path != loginPath || err != nil {
		t.Fatalf("PATH fallback = (%q, %v), want %q", path, err, loginPath)
	}
	preferred := filepath.Join(dir, "preferred-login")
	writeExecutable(t, preferred, "exit 0")
	loginCandidates = append([]string{preferred}, loginCandidates...)
	if path, err := resolveLoginBinary(); path != preferred || err != nil {
		t.Fatalf("preferred login = (%q, %v), want %q", path, err, preferred)
	}
}

func TestInstallRepairsMissingLogin(t *testing.T) {
	dir := terminalTestEnv(t)
	writeExecutable(t, filepath.Join(dir, "ttyd"), "exit 0")
	logPath := filepath.Join(dir, "opkg.log")
	t.Setenv("TERMINAL_TEST_OPKG_LOG", logPath)
	writeExecutable(t, filepath.Join(dir, "opkg"), `echo "$*" >> "$TERMINAL_TEST_OPKG_LOG"
if [ "$1" = install ]; then
  for package in "$@"; do
    if [ "$package" = shadow-login ]; then
      /bin/cp "$0" "${0%/*}/login"
    fi
  done
fi`)
	m := New(nopLogger{})
	if err := m.Install(context.Background()); err != nil {
		t.Fatal(err)
	}
	if !m.IsInstalled(context.Background()) {
		t.Fatal("installation must repair the missing login executable")
	}
	calls, err := os.ReadFile(logPath)
	if err != nil {
		t.Fatal(err)
	}
	if string(calls) != "update\ninstall ttyd shadow-login\n" {
		t.Fatalf("opkg calls = %q", calls)
	}
}

func TestInstallPreservesExistingLogin(t *testing.T) {
	dir := terminalTestEnv(t)
	for _, name := range []string{"ttyd", "login"} {
		writeExecutable(t, filepath.Join(dir, name), "exit 0")
	}
	writeExecutable(t, filepath.Join(dir, "opkg"), `if [ "$1" = update ] || [ "$*" = 'install ttyd' ]; then exit 0; fi
echo unexpected-package >&2
exit 1`)
	if err := New(nopLogger{}).Install(context.Background()); err != nil {
		t.Fatalf("install with an existing login should only install ttyd: %v", err)
	}
}

func TestInstallDetectsUnavailableDependencies(t *testing.T) {
	for _, tc := range []struct {
		name       string
		ttyd       bool
		opkgScript string
		wantError  string
	}{
		{name: "opkg failure", opkgScript: "echo package-unavailable >&2; exit 1", wantError: "package-unavailable"},
		{name: "ttyd still missing", opkgScript: "exit 0", wantError: "ttyd is unavailable"},
		{name: "login still missing", ttyd: true, opkgScript: "exit 0", wantError: "opkg install shadow-login"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			dir := terminalTestEnv(t)
			if tc.ttyd {
				writeExecutable(t, filepath.Join(dir, "ttyd"), "exit 0")
			}
			writeExecutable(t, filepath.Join(dir, "opkg"), tc.opkgScript)
			err := New(nopLogger{}).Install(context.Background())
			if err == nil || !strings.Contains(err.Error(), tc.wantError) {
				t.Fatalf("Install() = %v, want an error containing %q", err, tc.wantError)
			}
		})
	}
}

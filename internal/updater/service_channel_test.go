package updater

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/hoaxisr/awg-manager/internal/storage"
)

func TestCheckNow_ChannelVersions(t *testing.T) {
	const checksum = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"
	versions := map[string]string{channelStable: "2.21.4", channelDevelop: "2.22.0+r10"}
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		channel := strings.Split(strings.TrimPrefix(r.URL.Path, "/"), "/")[0]
		version, ok := versions[channel]
		if !ok || r.URL.Path != "/"+channel+"/Packages-"+archSuffix()+".gz" {
			http.NotFound(w, r)
			return
		}
		index := fmt.Sprintf("Package: awg-manager\nVersion: %s\nFilename: awg-manager_%s_%s-kn.ipk\nSHA256sum: %s\n",
			version, version, archSuffix(), checksum)
		w.Write(gzipBytes(t, index))
	}))
	defer srv.Close()
	withMockRepo(t, srv)
	releaseBaseURL += "/stable"
	developReleaseBaseURL += "/develop"

	for _, current := range []string{"2.20.6+r6", "2.21.4", "2.22.0+r9", "2.22.0+r10", "2.22.1"} {
		t.Run(current, func(t *testing.T) {
			dir := t.TempDir()
			store := storage.NewSettingsStore(dir)
			svc := New(current, store, nil, dir, nil)
			// Return to stable after checking develop to exercise cache replacement.
			for _, channel := range []string{channelStable, channelDevelop, channelStable} {
				if err := store.Update(func(s *storage.Settings) error {
					s.Updates.Channel = channel
					return nil
				}); err != nil {
					t.Fatal(err)
				}
				info := svc.CheckNow(context.Background())
				wantAvailable := current == "2.20.6+r6" || channel == channelDevelop &&
					(current == "2.21.4" || current == "2.22.0+r9")
				if info.Error != "" || info.Available != wantAvailable || info.CurrentVersion != current {
					t.Fatalf("%s: info = %+v, want available=%v", channel, info, wantAvailable)
				}
				if cached := svc.GetCached(); *cached != *info {
					t.Fatal("check result was not cached")
				}
				if wantAvailable {
					version := versions[channel]
					wantURL := fmt.Sprintf("%s/%s/awg-manager_%s_%s-kn.ipk", srv.URL, channel, version, archSuffix())
					if info.LatestVersion != version || info.DownloadURL != wantURL || info.SHA256 != checksum {
						t.Fatalf("%s: wrong release metadata: %+v", channel, info)
					}
				} else if info.DownloadURL != "" || info.SHA256 != "" {
					t.Fatalf("%s: stale package remained available: %+v", channel, info)
				}
			}
		})
	}
}

func TestReleaseURLsForChannel(t *testing.T) {
	oldStable, oldDevelop, oldChangelog := releaseBaseURL, developReleaseBaseURL, changelogURL
	releaseBaseURL = "https://mirror.test/stable/"
	developReleaseBaseURL = "https://mirror.test/develop/"
	changelogURL = "https://mirror.test/stable/CHANGELOG.md"
	t.Cleanup(func() { releaseBaseURL, developReleaseBaseURL, changelogURL = oldStable, oldDevelop, oldChangelog })
	for _, tc := range []struct{ name, base string }{
		{name: channelStable, base: "https://mirror.test/stable"},
		{name: channelDevelop, base: "https://mirror.test/develop"},
		{name: "", base: "https://mirror.test/stable"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := channelBaseURL(tc.name); got != tc.base {
				t.Fatalf("base = %q, want %q", got, tc.base)
			}
			if got := changelogURLForChannel(tc.name); got != tc.base+"/CHANGELOG.md" {
				t.Fatalf("changelog = %q", got)
			}
		})
	}
}

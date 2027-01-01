package updater

import (
	"context"
	"fmt"
	"net/http"
	"os"
	"path/filepath"
	"testing"

	"github.com/hoaxisr/awg-manager/internal/downloader"
	"github.com/hoaxisr/awg-manager/internal/storage"
)

func TestCheckNow_DevelopmentBuild(t *testing.T) {
	const base = "https://github.com/miuirussia/awg-manager/releases/download/latest"
	const version = "2.22.3+r10"
	for _, legacyChannel := range []string{"", "stable", "develop"} {
		name := legacyChannel
		if name == "" {
			name = "default settings"
		}
		t.Run(name, func(t *testing.T) {
			dir := t.TempDir()
			if legacyChannel != "" {
				settings := fmt.Sprintf(`{"schemaVersion":%d,"updates":{"channel":%q,"checkEnabled":true}}`, storage.CurrentSchemaVersion, legacyChannel)
				if err := os.WriteFile(filepath.Join(dir, "settings.json"), []byte(settings), 0o600); err != nil {
					t.Fatal(err)
				}
			}
			store := storage.NewSettingsStore(dir)
			if _, err := store.Load(); err != nil {
				t.Fatal(err)
			}
			filename := "awg-manager_" + version + "_" + archSuffix() + "-kn.ipk"
			var requested []string
			dl := &fakeDownloader{readAllFn: func(_ context.Context, req downloader.Request) ([]byte, downloader.ResponseMeta, error) {
				requested = append(requested, req.URL)
				switch req.URL {
				case base + "/Packages-" + archSuffix() + ".gz":
					return gzipBytes(t, "Package: awg-manager\nVersion: "+version+"\nFilename: "+filename+"\n"), downloader.ResponseMeta{StatusCode: http.StatusOK}, nil
				case base + "/CHANGELOG.md":
					return []byte("## " + version + " (2027-01-01)\n\n### Fixes\n- Update\n"), downloader.ResponseMeta{StatusCode: http.StatusOK}, nil
				default:
					t.Errorf("unexpected URL: %s", req.URL)
					return nil, downloader.ResponseMeta{StatusCode: http.StatusNotFound}, fmt.Errorf("unexpected URL")
				}
			}}
			svc := New("2.22.3+r9", store, nil, dir, nil)
			svc.SetDownloader(dl)
			info := svc.CheckNow(context.Background())
			if info.Error != "" || !info.Available || info.LatestVersion != version || info.DownloadURL != base+"/"+filename {
				t.Fatalf("update = %+v", info)
			}
			if cached := svc.GetCached(); *cached != *info {
				t.Fatal("check result was not cached")
			}
			if _, err := svc.GetChangelog(context.Background(), "2.22.3+r9", version); err != nil {
				t.Fatal(err)
			}
			if len(requested) != 2 || requested[1] != base+"/CHANGELOG.md" {
				t.Fatalf("requests = %v", requested)
			}
		})
	}
}

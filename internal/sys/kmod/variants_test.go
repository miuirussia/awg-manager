package kmod

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func writeModuleFixture(t *testing.T, path, data string) {
	t.Helper()
	if err := os.MkdirAll(filepath.Dir(path), 0755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(data), 0644); err != nil {
		t.Fatal(err)
	}
}

func TestKernelModulePath(t *testing.T) {
	dir := t.TempDir()
	base := filepath.Join(dir, "awg_proxy-mt7621.ko")
	variant := filepath.Join(dir, "4.9-ndm-6", filepath.Base(base))
	writeModuleFixture(t, variant, "module")
	for _, tc := range []struct {
		release string
		want    string
	}{
		{release: "4.9-ndm-6", want: variant},
		{release: "4.9-ndm-5", want: base},
		{release: "4.9-ndm-7", want: base},
		{release: "", want: base},
		{release: "../4.9-ndm-6", want: base},
		{release: "..", want: base},
	} {
		t.Run(tc.release, func(t *testing.T) {
			withKernel(t, tc.release)
			if got := KernelModulePath(base); got != tc.want {
				t.Fatalf("path = %q, want %q", got, tc.want)
			}
		})
	}
}

func TestBundledVariantsSurviveFirmwareChanges(t *testing.T) {
	for _, model := range []string{"KN-1812", "KN-4210"} {
		t.Run(model, func(t *testing.T) {
			setModulesDir(t, t.TempDir())
			withKernel(t, "4.9-ndm-6")
			for _, dir := range []string{"", "4.9-ndm-6"} {
				source := filepath.Join(BundledDir(), dir)
				release := "4.9-ndm-5"
				if dir != "" {
					release = dir
				}
				writeModuleFixture(t, filepath.Join(source, "amneziawg-KN-1812.ko"), "vermagic="+release+" SMP\x00")
				writeModuleFixture(t, filepath.Join(source, "amneziawg-KN-1811.ko"), "foreign")
				writeModuleFixture(t, filepath.Join(source, "version"), ExpectedKmodVersion)
			}
			l := &Loader{model: model}
			l.selectBundledModule()
			variant := filepath.Join(ModulesDir, "4.9-ndm-6", "amneziawg.ko")
			if l.ModulePath() != variant || readModelAt(l.metadataDir()) != model {
				t.Fatalf("wrong variant or marker: path=%q owner=%q", l.ModulePath(), readModelAt(l.metadataDir()))
			}
			if l.OnDiskVersion() != ExpectedKmodVersion {
				t.Fatalf("variant version = %q", l.OnDiskVersion())
			}
			if err := CheckKernelMatch(l.ModulePath()); err != nil {
				t.Fatal(err)
			}
			if _, err := os.Stat(BundledDir()); !os.IsNotExist(err) {
				t.Fatal("bundle not removed after selecting all variants")
			}
			for _, dir := range []string{"", "4.9-ndm-6"} {
				if _, err := os.Stat(filepath.Join(ModulesDir, dir, "amneziawg-KN-1811.ko")); !os.IsNotExist(err) {
					t.Fatal("foreign model retained")
				}
			}
			withKernel(t, "4.9-ndm-5")
			old := New()
			if old.ModulePath() != filepath.Join(ModulesDir, "amneziawg.ko") {
				t.Fatalf("firmware downgrade chose %q", old.ModulePath())
			}
			if err := CheckKernelMatch(old.ModulePath()); err != nil {
				t.Fatal(err)
			}
			withKernel(t, "4.9-ndm-6")
			if got := New().ModulePath(); got != variant {
				t.Fatalf("firmware upgrade chose %q", got)
			}
		})
	}
}

func TestEnsureModuleChecksVariantOwner(t *testing.T) {
	setModulesDir(t, t.TempDir())
	withKernel(t, "4.9-ndm-6")
	calls := stubRunCmd(t)
	variantDir := filepath.Join(ModulesDir, "4.9-ndm-6")
	path := filepath.Join(variantDir, "amneziawg.ko")
	writeModuleFixture(t, path, "vermagic=4.9-ndm-6 SMP\x00")
	if err := writeModel("KN-1812"); err != nil {
		t.Fatal(err)
	}
	if err := writeModelAt(variantDir, "KN-1811"); err != nil {
		t.Fatal(err)
	}
	l := &Loader{model: "KN-1812", modulePath: path}
	err := l.EnsureModule(context.Background())
	if err == nil || !strings.Contains(err.Error(), "refusing") {
		t.Fatalf("foreign variant accepted: %v", err)
	}
	for _, call := range *calls {
		if call == "insmod" {
			t.Fatal("foreign variant reached insmod")
		}
	}
}

func TestVariantMetadataUsesCustomDirectory(t *testing.T) {
	setModulesDir(t, t.TempDir()+string(os.PathSeparator))
	dir := filepath.Join(ModulesDir, "4.9-ndm-6")
	path := filepath.Join(dir, "amneziawg.ko")
	writeModuleFixture(t, path, "module")
	if err := writeVersionAt(ModulesDir, "legacy"); err != nil {
		t.Fatal(err)
	}
	if err := writeVersionAt(dir, "current"); err != nil {
		t.Fatal(err)
	}
	l := &Loader{modulePath: path}
	if got := l.OnDiskVersion(); got != "current" {
		t.Fatalf("version = %q, want current kernel's marker", got)
	}
}

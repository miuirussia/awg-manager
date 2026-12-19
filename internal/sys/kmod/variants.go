package kmod

import (
	"os"
	"path/filepath"
	"strings"
)

// KernelModulePath prefers a bundled variant for the running kernel. The
// original path remains available after a firmware downgrade; Load still checks
// the selected file's vermagic before insmod.
func KernelModulePath(path string) string {
	release := kernelRelease()
	invalid := release == "" || release == "." || release == ".."
	if invalid || filepath.Base(release) != release {
		return path
	}
	variant := filepath.Join(filepath.Dir(path), release, filepath.Base(path))
	if info, err := os.Stat(variant); err == nil && info.Mode().IsRegular() {
		return variant
	}
	return path
}

func isKernelDirectory(name string) bool {
	suffix, ok := strings.CutPrefix(name, "4.9-ndm-")
	if !ok || suffix == "" {
		return false
	}
	for _, c := range suffix {
		if c < '0' || c > '9' {
			return false
		}
	}
	return true
}

func (l *Loader) metadataDir() string {
	dir := filepath.Dir(l.modulePath)
	if filepath.Dir(dir) == filepath.Clean(ModulesDir) && isKernelDirectory(filepath.Base(dir)) {
		return dir
	}
	return ModulesDir
}

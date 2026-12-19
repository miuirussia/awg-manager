#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
source "$ROOT/scripts/lib/bundle-kmods.sh"
TEST_DIR=$(mktemp -d)
trap 'rm -rf "$TEST_DIR"' EXIT
for ENTWARE_ARCH in mipsel-3.4 mips-3.4 aarch64-3.10; do
    dest="$TEST_DIR/$ENTWARE_ARCH"
    bundle_amneziawg "$ROOT/prebuilt/kmod" "$dest/bundled" 3.1.20260906
    bundle_kmods awg_proxy "$ROOT/kmod/awg-proxy/out" "$dest"
    bundle_kmods awgm_relay "$ROOT/kmod/awgm-relay/out" "$dest"
    python3 "$ROOT/scripts/prepare-kmod-variants.py" --modules-dir "$dest"
    python3 - "$ROOT" "$dest" "$ENTWARE_ARCH" <<'PY'
from pathlib import Path
import hashlib
import json
import sys
root, dest = map(Path, sys.argv[1:3])
arch = sys.argv[3]
manifest = json.loads((root / 'kmod/compat-4.9-ndm-6.json').read_text())
patched_hashes = {m['source_sha256']: m['target_sha256'] for m in manifest['modules']}


def assert_module(path, source, kernel):
    original = source.read_bytes()
    result = path.read_bytes()
    if not kernel:
        assert result == original, path
        return
    assert hashlib.sha256(result).hexdigest() == patched_hashes[hashlib.sha256(original).hexdigest()], path
    assert len(result) == len(original), path
    assert sum(a != b for a, b in zip(original, result)) == 1, path


models, overrides, default = {
    'mipsel-3.4': (['1011', '1212', '1710', '1810', '1912'], ['KN-1011', 'mt7621', 'mt7628', 'en7528'], 'mt7621'),
    'mips-3.4': (['2010', '2112'], ['en7516'], 'mips'),
    'aarch64-3.10': (['1811', '1812', '3811'], ['mt7622', 'mt7981'], 'arm64'),
}[arch]
for kernel in ['', '4.9-ndm-6']:
    source = root / 'prebuilt/kmod'
    bundled = dest / 'bundled' / kernel
    expected = {'amneziawg-KN-' + model + '.ko' for model in models}
    actual = {p.name for p in bundled.glob('*.ko')}
    assert actual == expected, (arch, kernel, actual, expected)
    assert (bundled / 'version').read_text().strip() == '3.1.20260906'
    for name in expected:
        assert_module(bundled / name, source / name, kernel)
    for module, folder in [('awg_proxy', 'awg-proxy'), ('awgm_relay', 'awgm-relay')]:
        source = root / 'kmod' / folder / 'out'
        target = dest / kernel
        expected = {module + '.ko'} | {module + '-' + suffix + '.ko' for suffix in overrides}
        actual = {p.name for p in target.glob(module + '*.ko')}
        assert actual == expected, (arch, kernel, actual, expected)
        assert_module(target / (module + '.ko'), source / (module + '-' + default + '.ko'), kernel)
        for suffix in overrides:
            name = module + '-' + suffix + '.ko'
            assert_module(target / name, source / name, kernel)
print('PASS bundle architecture and both kernels:', arch)
PY
done

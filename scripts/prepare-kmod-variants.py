#!/usr/bin/env python3
"""Patch packaged modules for ndm-6 without modifying the source modules."""

import argparse
import hashlib
import json
from pathlib import Path
import struct

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "kmod/compat-4.9-ndm-6.json"


def sections(blob):
    if blob[:4] != b"\x7fELF" or len(blob) < 64:
        raise ValueError("not an ELF module")
    elf_class, byte_order = blob[4:6]
    if elf_class not in (1, 2) or byte_order not in (1, 2):
        raise ValueError("unsupported ELF format")
    endian = "<" if byte_order == 1 else ">"
    machine = struct.unpack_from(endian + "H", blob, 18)[0]
    if machine not in (8, 183):
        raise ValueError("expected a MIPS or AArch64 module")
    if elf_class == 1:
        offset = struct.unpack_from(endian + "I", blob, 32)[0]
        stride, count, string_index = struct.unpack_from(endian + "HHH", blob, 46)
        header_format = endian + "10I"
    else:
        offset = struct.unpack_from(endian + "Q", blob, 40)[0]
        stride, count, string_index = struct.unpack_from(endian + "HHH", blob, 58)
        header_format = endian + "IIQQQQIIQQ"
    headers = [struct.unpack_from(header_format, blob, offset + i * stride) for i in range(count)]
    string_header = headers[string_index]
    strings = blob[string_header[4]:string_header[4] + string_header[5]]
    return {
        strings[h[0]:strings.index(0, h[0])].decode(): (h[4], h[5], h[1])
        for h in headers
    }


def retarget(blob, source_release, target_release):
    if blob.endswith(b"~Module signature appended~\n"):
        raise ValueError("signed modules must be rebuilt and signed, not modified")
    old = b"vermagic=" + source_release.encode() + b" "
    new = b"vermagic=" + target_release.encode() + b" "
    if len(old) != len(new):
        raise ValueError("kernel release lengths differ")
    section_map = sections(blob)
    versions = section_map.get("__versions")
    if versions is not None and versions[1]:
        raise ValueError("modules with symbol CRCs must be rebuilt")
    start, size, _ = section_map[".modinfo"]
    metadata = blob[start:start + size]
    if metadata.count(old) != 1 or blob.count(old) != 1:
        raise ValueError("expected one source vermagic in .modinfo")
    at = start + metadata.index(old)
    result = blob[:at] + new + blob[at + len(old):]
    if len(result) != len(blob) or sections(result) != section_map:
        raise ValueError("ELF layout changed")
    for name, (offset, length, kind) in section_map.items():
        if name != ".modinfo" and kind != 8 and blob[offset:offset + length] != result[offset:offset + length]:
            raise ValueError(f"unexpected change in section {name}")
    return result


def verified_sources(manifest):
    source_release, target_release = manifest["source_kernel"], manifest["target_kernel"]
    candidates = {}
    for module in manifest["modules"]:
        source = ROOT / module["path"]
        blob = source.read_bytes()
        digest = hashlib.sha256(blob).hexdigest()
        if digest != module["source_sha256"]:
            raise ValueError(f"{module['path']}: source changed; compatibility must be audited again")
        candidate = retarget(blob, source_release, target_release)
        if hashlib.sha256(candidate).hexdigest() != module["target_sha256"]:
            raise ValueError(f"{module['path']}: patched module differs from the audited variant")
        candidates[digest] = candidate
    return candidates


def patch_directory(directory, candidates, target_release):
    if not directory.is_dir():
        raise ValueError(f"{directory}: module directory does not exist")
    outputs = []
    for source in sorted(directory.rglob("*.ko")):
        if target_release in source.relative_to(directory).parts:
            continue
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest not in candidates:
            raise ValueError(f"{source}: packaged module is not an audited source")
        candidate = candidates[digest]
        target = source.parent / target_release / source.name
        outputs.append((target, candidate))
    if not outputs:
        raise ValueError(f"{directory}: no source modules to patch")
    count = len(outputs)
    for target_dir in sorted({target.parent for target, _ in outputs}):
        version = target_dir.parent / "version"
        if version.is_file():
            outputs.append((target_dir / "version", version.read_bytes()))
    for target, candidate in outputs:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(target.name + ".tmp")
        temporary.write_bytes(candidate)
        temporary.replace(target)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="validate source hashes and patching without writing files")
    mode.add_argument("--modules-dir", type=Path, help="add kernel variants to the modules directory staged for an IPK")
    args = parser.parse_args()
    try:
        manifest = json.loads(MANIFEST.read_text())
        candidates = verified_sources(manifest)
        if args.check:
            print(f"Verified {len(manifest['modules'])} source modules for {manifest['target_kernel']}")
            return
        count = patch_directory(args.modules_dir, candidates, manifest["target_kernel"])
    except (OSError, ValueError, KeyError, IndexError, struct.error) as error:
        parser.error(str(error))
    print(f"Patched {count} packaged modules for {manifest['target_kernel']}")


if __name__ == "__main__":
    main()

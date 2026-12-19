#!/usr/bin/env python3
"""Reproduce audited ndm-6 variants without modifying the ndm-5 modules."""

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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the shipped variants without writing files")
    args = parser.parse_args()
    manifest = json.loads(MANIFEST.read_text())
    source_release, target_release = manifest["source_kernel"], manifest["target_kernel"]
    outputs = []
    for module in manifest["modules"]:
        source = ROOT / module["path"]
        blob = source.read_bytes()
        if hashlib.sha256(blob).hexdigest() != module["source_sha256"]:
            parser.error(f"{module['path']}: source changed; compatibility must be audited again")
        candidate = retarget(blob, source_release, target_release)
        target = source.parent / target_release / source.name
        if args.check:
            if not target.is_file() or target.read_bytes() != candidate:
                parser.error(f"{target.relative_to(ROOT)}: variant missing or stale")
        outputs.append((target, candidate))
    if not args.check:
        for target, candidate in outputs:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(".ko.tmp")
            temporary.write_bytes(candidate)
            temporary.replace(target)
    print(f"{'Verified' if args.check else 'Prepared'} {len(outputs)} modules for {target_release}")


if __name__ == "__main__":
    main()

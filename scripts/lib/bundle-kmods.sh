#!/bin/bash

# bundle_kmods NAME OUTDIR DEST — модули ядра NAME в IPK: arch-default как
# NAME.ko + SoC-файлы NAME-<soc>.ko той же разрядности/порядка байт.
# Общая раскладка awg_proxy и awgm_relay.
bundle_kmods() {
    local name="$1" outdir="$2" dest="$3"
    local count=0 default

    case "$ENTWARE_ARCH" in
        mipsel-3.4) default="$outdir/${name}-mt7621.ko" ;;
        mips-3.4)   default="$outdir/${name}-mips.ko" ;;
        aarch64-3.10) default="$outdir/${name}-arm64.ko" ;;
    esac
    if [[ -f "$default" ]]; then
        mkdir -p "$dest"
        cp "$default" "$dest/${name}.ko"
        count=$((count + 1))
        echo "Bundled ${name}.ko default ($(basename "$default"))"
    else
        echo "WARNING: $default not found, IPK will have no ${name} module"
    fi

    local ko filetype match koname
    for ko in "$outdir/${name}"-*.ko; do
        [[ -f "$ko" ]] || continue
        case "$(basename "$ko")" in
            "${name}-mips.ko"|"${name}-arm64.ko") continue ;;
        esac
        filetype=$(file -b "$ko")
        match=false
        case "$ENTWARE_ARCH" in
            mipsel-3.4)   [[ "$filetype" == *"LSB"*"MIPS"* ]] && match=true ;;
            mips-3.4)     [[ "$filetype" == *"MSB"*"MIPS"* ]] && match=true ;;
            aarch64-3.10) [[ "$filetype" == *"aarch64"* ]]     && match=true ;;
        esac
        if $match; then
            koname=$(basename "$ko" .ko | sed "s/${name}-//")
            mkdir -p "$dest"
            cp "$ko" "$dest/${name}-${koname}.ko"
            count=$((count + 1))
            echo "Bundled ${name} override: ${koname}"
        fi
    done

    echo "Total ${name} modules bundled: $count"

    local kernel_dir
    for kernel_dir in "$outdir"/4.9-ndm-*; do
        [[ -d "$kernel_dir" ]] || continue
        bundle_kmods "$name" "$kernel_dir" "$dest/$(basename "$kernel_dir")"
    done
}

bundle_amneziawg() {
    local source="$1" dest="$2" version="$3"
    local count=0 ko filetype match kernel_dir
    for ko in "$source"/amneziawg-*.ko; do
        [[ -f "$ko" ]] || continue
        filetype=$(file -b "$ko")
        match=false
        case "$ENTWARE_ARCH" in
            mipsel-3.4)   [[ "$filetype" == *"LSB"*"MIPS"* ]] && match=true ;;
            mips-3.4)     [[ "$filetype" == *"MSB"*"MIPS"* ]] && match=true ;;
            aarch64-3.10) [[ "$filetype" == *"aarch64"* ]]     && match=true ;;
        esac
        if $match; then
            mkdir -p "$dest"
            cp "$ko" "$dest/"
            count=$((count + 1))
        fi
    done
    if [[ "$count" -gt 0 ]]; then
        echo "$version" > "$dest/version"
        echo "Bundled $count AmneziaWG modules ($version) from $source for $ENTWARE_ARCH"
    fi
    for kernel_dir in "$source"/4.9-ndm-*; do
        [[ -d "$kernel_dir" ]] || continue
        bundle_amneziawg "$kernel_dir" "$dest/$(basename "$kernel_dir")" "$version"
    done
}

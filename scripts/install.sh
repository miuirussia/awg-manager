#!/bin/sh
# AWG Manager — установщик для роутеров Keenetic
#
# Установка / обновление из GitHub Releases. Нужен curl или wget с HTTPS:
#   curl -fsSL https://raw.githubusercontent.com/miuirussia/awg-manager/develop/scripts/install.sh | sh
#   curl -fsSL https://raw.githubusercontent.com/miuirussia/awg-manager/develop/scripts/install.sh | sh -s -- develop
#
# Повторный запуск обновляет только до более новой версии выбранного канала.

set -e

CHANNEL="${1:-${AWG_UPDATE_CHANNEL:-develop}}"

info()  { printf "\033[1;32m[+]\033[0m %s\n" "$1"; }
warn()  { printf "\033[1;33m[!]\033[0m %s\n" "$1"; }
error() { printf "\033[1;31m[-]\033[0m %s\n" "$1"; exit 1; }

# --- Определение архитектуры IPK ---
detect_arch() {
    info "Определяю архитектуру..."
    ARCH=$(opkg print-architecture 2>/dev/null | awk '
        $1 == "arch" {
            arch = $2
            sub(/[_-]kn.*$/, "", arch)
            if (arch ~ /^(mipsel-3[.]4|mips-3[.]4|aarch64-3[.]10)$/ && $3 + 0 >= priority) {
                best = arch
                priority = $3 + 0
            }
        }
        END { print best }
    ')
    [ -z "$ARCH" ] && error "Не удалось определить архитектуру. Это роутер Keenetic с Entware?"
    info "Архитектура: $ARCH"
}

# --- Канал и загрузка релизов ---
select_release() {
    case "$CHANNEL" in
        stable) RELEASE_BASE="https://github.com/miuirussia/awg-manager/releases/latest/download" ;;
        develop) RELEASE_BASE="https://github.com/miuirussia/awg-manager/releases/download/latest" ;;
        *) error "Неизвестный канал: $CHANNEL (ожидается stable или develop)" ;;
    esac
    RELEASE_BASE="${AWG_RELEASE_BASE_URL:-$RELEASE_BASE}"
    RELEASE_BASE="${RELEASE_BASE%/}"
}

download() {
    if command -v curl >/dev/null 2>&1; then
        curl -fL --connect-timeout 15 --max-time 300 --retry 2 -o "$2" "$1" && return 0
    fi
    if command -v wget >/dev/null 2>&1; then
        wget -T 30 -O "$2" "$1" && return 0
    fi
    error "Не удалось скачать $1. Нужен доступ к GitHub и curl или wget с поддержкой HTTPS."
}

# --- Установить / обновить конкретный IPK из GitHub Releases ---
install_awg_manager() {
    select_release
    BEFORE=$(opkg list-installed 2>/dev/null | awk '/^awg-manager /{print $3}')

    WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/awg-manager-install.XXXXXX")
    trap 'rm -rf "$WORK_DIR"' 0
    trap 'exit 1' 1 2 15

    info "Проверяю последнюю версию ($CHANNEL)..."
    download "$RELEASE_BASE/Packages-$ARCH.gz" "$WORK_DIR/Packages.gz"
    gzip -dc "$WORK_DIR/Packages.gz" > "$WORK_DIR/Packages" || error "Повреждён индекс релиза"
    awk '
        BEGIN { RS = ""; FS = "\n" }
        {
            package = version = filename = checksum = ""
            for (i = 1; i <= NF; i++) {
                if ($i ~ /^Package: /) package = substr($i, 10)
                if ($i ~ /^Version: /) version = substr($i, 10)
                if ($i ~ /^Filename: /) filename = substr($i, 11)
                if ($i ~ /^SHA256sum: /) checksum = substr($i, 12)
            }
            if (package == "awg-manager") {
                print version; print filename; print checksum
                exit
            }
        }
    ' "$WORK_DIR/Packages" > "$WORK_DIR/package"
    VERSION=$(sed -n '1p' "$WORK_DIR/package")
    FILENAME=$(sed -n '2p' "$WORK_DIR/package")
    SHA256=$(sed -n '3p' "$WORK_DIR/package")
    case "$VERSION" in
        ''|*[!0-9A-Za-z.+_-]*) error "Некорректная версия в индексе релиза" ;;
    esac
    [ "$FILENAME" = "awg-manager_${VERSION}_${ARCH}-kn.ipk" ] || error "Некорректное имя IPK в индексе релиза"
    case "$SHA256" in
        ''|*[!0-9a-fA-F]*) error "Некорректная SHA256 в индексе релиза" ;;
    esac
    [ "${#SHA256}" -eq 64 ] || error "Некорректная SHA256 в индексе релиза"

    if [ -n "$BEFORE" ] && opkg compare-versions "$BEFORE" '>=' "$VERSION"; then
        info "Установлено $BEFORE, в канале $CHANNEL — $VERSION. Обновление не требуется."
        return
    fi

    IPK_PATH="$WORK_DIR/$FILENAME"
    info "Скачиваю $VERSION из GitHub Releases..."
    download "$RELEASE_BASE/$FILENAME" "$IPK_PATH"
    printf '%s  %s\n' "$SHA256" "$IPK_PATH" > "$WORK_DIR/SHA256SUMS"
    sha256sum -c "$WORK_DIR/SHA256SUMS" || error "SHA256 пакета не совпадает. Установка отменена."

    info "Обновляю индексы зависимостей (opkg update)..."
    if ! opkg update >/dev/null 2>&1; then
        warn "opkg update вернул ошибку — продолжаем, возможно другой репозиторий недоступен"
    fi

    info "Устанавливаю $FILENAME..."
    opkg install "$IPK_PATH" || error "Не удалось установить пакет. См. вывод opkg выше."

    AFTER=$(opkg list-installed 2>/dev/null | awk '/^awg-manager /{print $3}')
    [ "$AFTER" = "$VERSION" ] || error "Ожидалась версия $VERSION, установлена: ${AFTER:-нет}"

    if [ -z "$BEFORE" ]; then
        info "Установлено: $AFTER"
    else
        info "Обновлено: $BEFORE → $AFTER"
    fi
}

# --- Запуск сервиса (belt-and-braces: post-install обычно уже запустил) ---
start_service() {
    info "Проверяю что сервис запущен..."
    /opt/etc/init.d/S99awg-manager restart 2>/dev/null \
        || /opt/bin/awg-manager --service start 2>/dev/null \
        || warn "Не удалось запустить автоматически. Запустите вручную: /opt/etc/init.d/S99awg-manager start"
}

# --- Проверка работоспособности ---
# Busybox wget достаточно для plain-HTTP проверки на localhost.
probe_health() {
    wget -q -O /dev/null "$1" 2>/dev/null
}

health_check() {
    PORT=$(sed -n 's/.*"port"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' \
        /opt/etc/awg-manager/settings.json 2>/dev/null | head -n 1)
    [ -z "$PORT" ] && PORT=2222

    info "Проверяю работоспособность (порт $PORT)..."

    attempts=0
    max_attempts=3
    while [ "$attempts" -lt "$max_attempts" ]; do
        attempts=$((attempts + 1))
        if probe_health "http://127.0.0.1:${PORT}/api/health"; then
            info "Сервис работает!"
            return 0
        fi
        [ "$attempts" -lt "$max_attempts" ] && sleep 2
    done

    warn "Сервис не отвечает на порту $PORT (может потребоваться больше времени для запуска)"
}

# --- Показать URL доступа ---
show_access_url() {
    PORT=$(sed -n 's/.*"port"[[:space:]]*:[[:space:]]*\([0-9][0-9]*\).*/\1/p' \
        /opt/etc/awg-manager/settings.json 2>/dev/null)
    [ -z "$PORT" ] && PORT=2222

    IP=$(ip -4 addr show br0 2>/dev/null | awk '/inet /{sub(/\/.*/, "", $2); print $2; exit}')
    [ -z "$IP" ] && IP="192.168.1.1"

    echo ""
    info "========================================"
    info "  AWG Manager: http://${IP}:${PORT}"
    info "========================================"
    echo ""
}

# --- Main ---
detect_arch
install_awg_manager
start_service
health_check
show_access_url

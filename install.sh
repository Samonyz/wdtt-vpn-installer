#!/bin/bash
# ==============================================================================
#  WDTT VPN — управление сервером на VPS: установка / удаление / статус.
#  Запускать С ЛОКАЛЬНОЙ МАШИНЫ (не на самом VPS) — скрипт сам подключится
#  по SSH и сделает всё нужное. Требует sshpass ИЛИ настроенный SSH-ключ.
#
#  Ничего не хранит локально: при установке/удалении сам скачивает
#  актуальный официальный релиз WDTT с GitHub прямо на VPS (APK — обычный
#  zip-архив, оттуда достаются assets/server и assets/deploy.sh).
#
#  Использование:
#    ./install.sh                                   — интерактивное меню
#    ./install.sh install   <vps_ip> [user] [port]  — установить
#    ./install.sh uninstall <vps_ip> [user] [port]  — снести
#    ./install.sh status    <vps_ip> [user] [port]  — проверить статус
#
#  Пароль SSH запрашивается интерактивно (не передавайте аргументом — осядет
#  в истории шелла). Пустой ввод — попытка зайти по SSH-ключу.
#
#  Пароль владельца WDTT-сервера (при установке) генерируется автоматически
#  и только печатается в конце — никуда не сохраняется.
# ==============================================================================
set -euo pipefail

REPO="amurcanov/proxy-turn-vk-android"
DTLS_PORT="${WDTT_DTLS_PORT:-56000}"
WG_PORT="${WDTT_WG_PORT:-56001}"

ACTION="${1:-}"
case "$ACTION" in
    install|uninstall|status) shift ;;
    "")
        echo "Что делаем?"
        echo "  1) Установить WDTT"
        echo "  2) Удалить WDTT с сервера"
        echo "  3) Проверить статус"
        read -rp "Выбор [1-3]: " choice
        case "$choice" in
            1) ACTION="install" ;;
            2) ACTION="uninstall" ;;
            3) ACTION="status" ;;
            *) echo "Отменено."; exit 1 ;;
        esac
        ;;
    *)
        echo "Неизвестное действие: $ACTION" >&2
        echo "Использование: $0 [install|uninstall|status] <vps_ip> [ssh_user] [ssh_port]" >&2
        exit 1
        ;;
esac

VPS_IP="${1:-}"
if [ -z "$VPS_IP" ]; then
    read -rp "IP или домен VPS: " VPS_IP
fi
SSH_USER="${2:-root}"
SSH_PORT="${3:-22}"

echo "== WDTT VPN [$ACTION] — $SSH_USER@$VPS_IP:$SSH_PORT =="

read -rsp "Пароль SSH для $SSH_USER@$VPS_IP (Enter, если вход по ключу): " SSH_PASS
echo

ssh_cmd() {
    if [ -n "$SSH_PASS" ]; then
        sshpass -p "$SSH_PASS" ssh -o StrictHostKeyChecking=accept-new -p "$SSH_PORT" "$SSH_USER@$VPS_IP" "$@"
    else
        ssh -o StrictHostKeyChecking=accept-new -p "$SSH_PORT" "$SSH_USER@$VPS_IP" "$@"
    fi
}

fetch_deploy_only() {
    # shellcheck disable=SC2087
    ssh_cmd bash <<REMOTE
set -euo pipefail
command -v curl  >/dev/null 2>&1 || (apt-get update -y && apt-get install -y curl)  || (dnf install -y curl)  || (yum install -y curl)
command -v unzip >/dev/null 2>&1 || (apt-get update -y && apt-get install -y unzip) || (dnf install -y unzip) || (yum install -y unzip)

APK_URL="\$(curl -s https://api.github.com/repos/$REPO/releases/latest \
    | grep -o '"browser_download_url": *"[^"]*universal\.apk"' \
    | sed -E 's/.*"(https[^"]+)"/\1/')"

if [ -z "\$APK_URL" ]; then
    echo "✗ Не удалось найти ссылку на APK в последнем релизе $REPO" >&2
    exit 1
fi

rm -rf /tmp/wdtt-fetch && mkdir -p /tmp/wdtt-fetch
curl -sL -o /tmp/wdtt-fetch/wdtt.apk "\$APK_URL"
unzip -o -q /tmp/wdtt-fetch/wdtt.apk assets/deploy.sh -d /tmp/wdtt-fetch
mv /tmp/wdtt-fetch/assets/deploy.sh /tmp/deploy.sh
chmod +x /tmp/deploy.sh
rm -rf /tmp/wdtt-fetch
echo "  ✓ deploy.sh получен"
REMOTE
}

do_install() {
    echo "[1/4] Проверка занятости портов $DTLS_PORT/udp и $WG_PORT/udp..."
    BUSY="$(ssh_cmd "ss -tulnp | grep -E ':(${DTLS_PORT}|${WG_PORT}) ' || true")"
    if [ -n "$BUSY" ]; then
        echo "  Порт(ы) заняты:"
        echo "$BUSY" | sed 's/^/  /'
        read -rp "  Продолжить установку поверх (может конфликтовать)? [y/N] " ans
        [ "${ans,,}" = "y" ] || { echo "Отменено."; exit 1; }
    else
        echo "  Свободны."
    fi

    echo "[2/4] Генерация пароля владельца сервера..."
    WDTT_PASSWORD="$(openssl rand -hex 12)"

    echo "[3/4] Скачивание актуального релиза WDTT и извлечение серверной части — на самом VPS..."
    # shellcheck disable=SC2087
    ssh_cmd bash <<REMOTE
set -euo pipefail
command -v curl  >/dev/null 2>&1 || (apt-get update -y && apt-get install -y curl)  || (dnf install -y curl)  || (yum install -y curl)
command -v unzip >/dev/null 2>&1 || (apt-get update -y && apt-get install -y unzip) || (dnf install -y unzip) || (yum install -y unzip)

APK_URL="\$(curl -s https://api.github.com/repos/$REPO/releases/latest \
    | grep -o '"browser_download_url": *"[^"]*universal\.apk"' \
    | sed -E 's/.*"(https[^"]+)"/\1/')"

if [ -z "\$APK_URL" ]; then
    echo "✗ Не удалось найти ссылку на APK в последнем релизе $REPO" >&2
    exit 1
fi

echo "  APK: \$APK_URL"
rm -rf /tmp/wdtt-fetch && mkdir -p /tmp/wdtt-fetch
curl -sL -o /tmp/wdtt-fetch/wdtt.apk "\$APK_URL"
unzip -o -q /tmp/wdtt-fetch/wdtt.apk assets/server assets/deploy.sh -d /tmp/wdtt-fetch

mv /tmp/wdtt-fetch/assets/server    /tmp/wdtt-server
mv /tmp/wdtt-fetch/assets/deploy.sh /tmp/deploy.sh
chmod +x /tmp/wdtt-server /tmp/deploy.sh
rm -rf /tmp/wdtt-fetch
echo "  ✓ wdtt-server и deploy.sh извлечены в /tmp"
REMOTE

    echo "[4/4] Запуск установщика на VPS (systemd-сервис wdtt.service)..."
    ssh_cmd "WDTT_DTLS_PORT=$DTLS_PORT WDTT_WG_PORT=$WG_PORT WDTT_ARGS='-password $WDTT_PASSWORD' bash /tmp/deploy.sh install"

    echo "Проверка сервиса..."
    ssh_cmd "systemctl is-active wdtt && ss -tulnp | grep -E ':(${DTLS_PORT}|${WG_PORT}) '"

    cat <<EOF

══════════════════════════════════════════════════════════════
✅ Готово. Данные для вкладки Tunnel в приложении WDTT:

   Server IP:  $VPS_IP
   Password:   $WDTT_PASSWORD

Пароль нигде не сохранён — запиши его сейчас (менеджер паролей).
VK-хэш для звонка получи отдельно в приложении ВК (см. README.md).
══════════════════════════════════════════════════════════════
EOF
}

do_uninstall() {
    read -rp "Это полностью снесёт WDTT на $VPS_IP (сервис, бинарник, /etc/wdtt с паролями, firewall-правила). Продолжить? [y/N] " ans
    [ "${ans,,}" = "y" ] || { echo "Отменено."; exit 1; }

    echo "[1/2] Скачивание deploy.sh для корректного удаления..."
    fetch_deploy_only

    echo "[2/2] Удаление WDTT (сервис, бинарник, NAT/firewall правила, /etc/wdtt)..."
    # deploy.sh uninstall сам сносит systemd-юнит/процесс/бинарник, но
    # сознательно оставляет /etc/wdtt/passwords.json — добираем руками.
    # Правило на 22/tcp (SSH) не трогаем — не связано с WDTT по сути, только
    # по комментарию, лезть в SSH-доступ на чужой машине без нужды не стоит.
    ssh_cmd "bash /tmp/deploy.sh uninstall && \
        rm -rf /etc/wdtt && \
        rm -f /tmp/deploy.sh && \
        (iptables -D INPUT -p udp --dport ${WG_PORT} -m comment --comment WDTT_MIRRORED -j ACCEPT 2>/dev/null || true) && \
        (iptables -D INPUT -p udp --dport ${DTLS_PORT} -m comment --comment WDTT_MIRRORED -j ACCEPT 2>/dev/null || true)"

    echo "✅ WDTT полностью удалён с $VPS_IP."
}

do_status() {
    echo "Статус WDTT на $VPS_IP:"
    ssh_cmd "
        if systemctl list-unit-files wdtt.service >/dev/null 2>&1; then
            systemctl status wdtt --no-pager || true
        else
            echo 'wdtt.service не установлен.'
        fi
        echo
        echo '--- порты ---'
        ss -tulnp | grep -E ':(${DTLS_PORT}|${WG_PORT}) ' || echo 'Порты ${DTLS_PORT}/${WG_PORT} свободны.'
    "
}

case "$ACTION" in
    install)   do_install ;;
    uninstall) do_uninstall ;;
    status)    do_status ;;
esac

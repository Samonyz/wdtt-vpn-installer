"""
Общая логика установки WDTT VPN сервера на VPS — используется и консольной
версией (install.py), и GUI-версией (install_gui.py). Ничего не хранит
локально: скачивает актуальный релиз WDTT прямо на VPS по SSH.
"""

import secrets
from typing import Callable, Optional

import paramiko

REPO = "amurcanov/proxy-turn-vk-android"
DEFAULT_DTLS_PORT = 56000
DEFAULT_WG_PORT = 56001

REMOTE_FETCH_SCRIPT = r"""
set -euo pipefail
command -v curl  >/dev/null 2>&1 || (apt-get update -y && apt-get install -y curl)  || (dnf install -y curl)  || (yum install -y curl)
command -v unzip >/dev/null 2>&1 || (apt-get update -y && apt-get install -y unzip) || (dnf install -y unzip) || (yum install -y unzip)

APK_URL="$(curl -s https://api.github.com/repos/{repo}/releases/latest \
    | grep -o '"browser_download_url": *"[^"]*universal\.apk"' \
    | sed -E 's/.*"(https[^"]+)"/\1/')"

if [ -z "$APK_URL" ]; then
    echo "FETCH_ERROR: не удалось найти ссылку на APK в последнем релизе" >&2
    exit 1
fi

echo "APK_URL: $APK_URL"
rm -rf /tmp/wdtt-fetch && mkdir -p /tmp/wdtt-fetch
curl -sL -o /tmp/wdtt-fetch/wdtt.apk "$APK_URL"
unzip -o -q /tmp/wdtt-fetch/wdtt.apk assets/server assets/deploy.sh -d /tmp/wdtt-fetch

mv /tmp/wdtt-fetch/assets/server    /tmp/wdtt-server
mv /tmp/wdtt-fetch/assets/deploy.sh /tmp/deploy.sh
chmod +x /tmp/wdtt-server /tmp/deploy.sh
rm -rf /tmp/wdtt-fetch
echo "FETCH_OK"
""".format(repo=REPO)

REMOTE_UNINSTALL_FETCH_SCRIPT = r"""
set -euo pipefail
command -v curl  >/dev/null 2>&1 || (apt-get update -y && apt-get install -y curl)  || (dnf install -y curl)  || (yum install -y curl)
command -v unzip >/dev/null 2>&1 || (apt-get update -y && apt-get install -y unzip) || (dnf install -y unzip) || (yum install -y unzip)

APK_URL="$(curl -s https://api.github.com/repos/{repo}/releases/latest \
    | grep -o '"browser_download_url": *"[^"]*universal\.apk"' \
    | sed -E 's/.*"(https[^"]+)"/\1/')"

if [ -z "$APK_URL" ]; then
    echo "FETCH_ERROR: не удалось найти ссылку на APK в последнем релизе" >&2
    exit 1
fi

rm -rf /tmp/wdtt-fetch && mkdir -p /tmp/wdtt-fetch
curl -sL -o /tmp/wdtt-fetch/wdtt.apk "$APK_URL"
unzip -o -q /tmp/wdtt-fetch/wdtt.apk assets/deploy.sh -d /tmp/wdtt-fetch
mv /tmp/wdtt-fetch/assets/deploy.sh /tmp/deploy.sh
chmod +x /tmp/deploy.sh
rm -rf /tmp/wdtt-fetch
echo "FETCH_OK"
""".format(repo=REPO)

# deploy.sh uninstall сам сносит systemd-юнит, процесс и бинарник, но
# сознательно оставляет /etc/wdtt/passwords.json (на случай переустановки) —
# добираем его руками. Также убираем два точечных iptables-правила под
# порты WDTT (мигрированные из nft при установке); строку с 22/tcp (SSH)
# не трогаем — не связана с WDTT по сути, только по комментарию, лезть
# в SSH-доступ на чужой машине без необходимости не стоит.
REMOTE_UNINSTALL_CLEANUP_SCRIPT = r"""
set -uo pipefail
bash /tmp/deploy.sh uninstall
rm -rf /etc/wdtt
rm -f /tmp/deploy.sh
iptables -D INPUT -p udp --dport {wg_port} -m comment --comment WDTT_MIRRORED -j ACCEPT 2>/dev/null || true
iptables -D INPUT -p udp --dport {dtls_port} -m comment --comment WDTT_MIRRORED -j ACCEPT 2>/dev/null || true
echo "UNINSTALL_DONE"
"""


class InstallError(Exception):
    pass


def _run_remote(client: "paramiko.SSHClient", command: str, log: Callable[[str], None]) -> int:
    stdin, stdout, stderr = client.exec_command(command, get_pty=True)
    for line in iter(stdout.readline, ""):
        log(line.rstrip("\n"))
    return stdout.channel.recv_exit_status()


def _connect(vps_ip: str, ssh_user: str, ssh_port: int, ssh_password: str, log: Callable[[str], None]) -> "paramiko.SSHClient":
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    log(f"Подключаюсь к {ssh_user}@{vps_ip}:{ssh_port}...")
    try:
        client.connect(
            hostname=vps_ip,
            port=ssh_port,
            username=ssh_user,
            password=ssh_password,
            timeout=15,
            look_for_keys=False,
            allow_agent=False,
        )
    except Exception as e:
        raise InstallError(f"Не удалось подключиться: {e}") from e
    return client


def install(
    vps_ip: str,
    ssh_user: str,
    ssh_port: int,
    ssh_password: str,
    log: Callable[[str], None] = print,
    confirm_busy_ports: Callable[[str], bool] = lambda busy: False,
    dtls_port: int = DEFAULT_DTLS_PORT,
    wg_port: int = DEFAULT_WG_PORT,
) -> str:
    """
    Полный цикл установки. Возвращает сгенерированный пароль владельца
    WDTT-сервера при успехе. Бросает InstallError при любой ошибке или
    отмене пользователем.
    """
    client = _connect(vps_ip, ssh_user, ssh_port, ssh_password, log)

    try:
        log("[1/4] Проверка занятости портов...")
        _, stdout, _ = client.exec_command(
            f"ss -tulnp | grep -E ':({dtls_port}|{wg_port}) ' || true"
        )
        busy = stdout.read().decode(errors="replace").strip()
        if busy:
            log("Порт(ы) заняты:\n" + busy)
            if not confirm_busy_ports(busy):
                raise InstallError("Отменено пользователем (порты заняты).")
        else:
            log("Порты свободны.")

        log("[2/4] Генерация пароля владельца сервера...")
        wdtt_password = secrets.token_hex(12)

        log("[3/4] Скачивание актуального релиза WDTT и извлечение серверной части — на VPS...")
        code = _run_remote(client, REMOTE_FETCH_SCRIPT, log)
        if code != 0:
            raise InstallError(f"Ошибка на этапе скачивания (код {code})")

        log("[4/4] Запуск установщика (systemd-сервис wdtt.service)...")
        install_cmd = (
            f"WDTT_DTLS_PORT={dtls_port} WDTT_WG_PORT={wg_port} "
            f"WDTT_ARGS='-password {wdtt_password}' bash /tmp/deploy.sh install"
        )
        code = _run_remote(client, install_cmd, log)
        if code != 0:
            raise InstallError(f"Установка завершилась с ошибкой (код {code})")

        log("Проверка сервиса...")
        _run_remote(
            client,
            f"systemctl is-active wdtt && ss -tulnp | grep -E ':({dtls_port}|{wg_port}) '",
            log,
        )

        return wdtt_password
    finally:
        client.close()


def uninstall(
    vps_ip: str,
    ssh_user: str,
    ssh_port: int,
    ssh_password: str,
    log: Callable[[str], None] = print,
    dtls_port: int = DEFAULT_DTLS_PORT,
    wg_port: int = DEFAULT_WG_PORT,
) -> None:
    """
    Полное удаление WDTT с сервера: сервис, бинарник, systemd-юнит,
    /etc/wdtt (включая passwords.json) и точечные iptables-правила под
    порты WDTT. Бросает InstallError при любой ошибке.
    """
    client = _connect(vps_ip, ssh_user, ssh_port, ssh_password, log)

    try:
        log("[1/2] Скачивание deploy.sh для корректного удаления...")
        code = _run_remote(client, REMOTE_UNINSTALL_FETCH_SCRIPT, log)
        if code != 0:
            raise InstallError(f"Ошибка на этапе скачивания deploy.sh (код {code})")

        log("[2/2] Удаление WDTT (сервис, бинарник, NAT/firewall правила, /etc/wdtt)...")
        cleanup_script = REMOTE_UNINSTALL_CLEANUP_SCRIPT.format(dtls_port=dtls_port, wg_port=wg_port)
        code = _run_remote(client, cleanup_script, log)
        if code != 0:
            raise InstallError(f"Удаление завершилось с ошибкой (код {code})")
    finally:
        client.close()

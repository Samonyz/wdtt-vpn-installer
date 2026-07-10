#!/usr/bin/env python3
"""
Консольная версия установщика WDTT VPN сервера (Linux/macOS/Windows-консоль).
Для GUI-версии см. install_gui.py.
"""

import getpass
import sys

if sys.platform == "win32":
    import os

    os.system("chcp 65001 > nul")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")

try:
    from installer_core import InstallError, install
except ImportError:
    print("Не найден installer_core.py — должен лежать рядом с install.py")
    sys.exit(1)


def main() -> None:
    print("== WDTT VPN — установка ==\n")

    vps_ip = input("IP или домен VPS: ").strip()
    ssh_user = input("SSH-пользователь [root]: ").strip() or "root"
    ssh_port_raw = input("SSH-порт [22]: ").strip() or "22"
    ssh_port = int(ssh_port_raw)
    ssh_password = getpass.getpass(f"Пароль SSH для {ssh_user}@{vps_ip}: ")

    def confirm_busy(busy: str) -> bool:
        ans = input("  Продолжить установку поверх (может конфликтовать)? [y/N] ").strip().lower()
        return ans == "y"

    try:
        wdtt_password = install(
            vps_ip=vps_ip,
            ssh_user=ssh_user,
            ssh_port=ssh_port,
            ssh_password=ssh_password,
            log=print,
            confirm_busy_ports=confirm_busy,
        )
    except InstallError as e:
        print(f"\n✗ {e}")
        sys.exit(1)

    print(
        "\n"
        + "=" * 64
        + "\n✅ Готово. Данные для вкладки Tunnel в приложении WDTT:\n\n"
        f"   Server IP:  {vps_ip}\n"
        f"   Password:   {wdtt_password}\n\n"
        "Пароль нигде не сохранён — запиши его сейчас (менеджер паролей).\n"
        "VK-хэш для звонка получи отдельно в приложении ВК (см. README.md).\n"
        + "=" * 64
    )


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\nПрервано пользователем.")
        sys.exit(1)

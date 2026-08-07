*[English](README.en.md) | Русский*

# wdtt-vpn-installer

Кроссплатформенный установщик для [WDTT](https://github.com/amurcanov/proxy-turn-vk-android) — VPN, туннелирующий трафик через TURN-сервера VK под видом видеозвонка, чтобы обходить блокировки/замедления мобильного интернета (например, российские "белые списки").

Разворачивает WDTT-сервер на твоём VPS. Ничего не кэшируется локально — каждый запуск качает актуальный официальный релиз прямо на VPS по SSH.

```
Телефон (приложение WDTT, VpnService)
  → локальный WireGuard
  → RTP/DTLS (маскировка под звонок VK)
  → TURN-релей VK
  → wdtt-server на VPS (56000/udp)
  → внутренний WireGuard (56001/udp)
  → интернет
```

## Содержание

- [Быстрый старт](#быстрый-старт)
- [Без установки чего-либо: Secure Shell + one-liner](#без-установки-чего-либо-secure-shell--one-liner)
- [Android-приложение](#android-приложение)
- [iOS-приложение](#ios-приложение)
- [Что где на сервере](#что-где-на-сервере)
- [Доверие к SSH-хосту](#доверие-к-ssh-хосту)
- [Лицензии](#лицензии)
- [Безопасность](#безопасность)

## Быстрый старт

| Платформа | Запуск |
|---|---|
| Windows | `assets/wdtt-install-gui.exe` |
| Linux / macOS | `./install.sh` |

```bash
./install.sh                                   # интерактивное меню
./install.sh install   <vps_ip> [user] [port]
./install.sh uninstall <vps_ip> [user] [port]
./install.sh status    <vps_ip> [user] [port]
```

`install` проверяет конфликты портов (56000/56001), генерирует случайный пароль сервера, качает актуальный релиз WDTT на VPS и запускает его установщик. `uninstall` сносит сервис, бинарник, `/etc/wdtt` и добавленные iptables-правила. Пароль печатается один раз в конце и никуда не сохраняется.

Windows-GUI (`install_gui.py` → PyInstaller) делает то же самое через общий `installer_core.py`, на [paramiko](https://www.paramiko.org/) — чистом Python SSH-клиенте, поэтому OpenSSH на машине не нужен вообще.

Собрать самому вместо доверия готовому бинарнику:
```powershell
pip install paramiko pyinstaller
pyinstaller --onefile --windowed --name wdtt-install-gui install_gui.py
```

## Без установки чего-либо: Secure Shell + one-liner

Работает на любой ОС с Chrome/Chromium, скачивать ничего кроме расширения не нужно:

1. Поставь [Secure Shell](https://chromewebstore.google.com/detail/secure-shell/iodihamcpbpeioajjeobimgagajmlibd) — SSH-клиент от самого Google (OpenSSH, скомпилированный в WebAssembly, коннектится напрямую к sshd на твоём VPS, без посредников).
2. Подключись: `chrome-extension://iodihamcpbpeioajjeobimgagajmlibd/html/nassh.html#root@<ip_твоего_vps>` (или просто открой расширение и введи вручную). Пароль SSH вводится в терминал, а не на веб-страницу.
3. После подключения выполни:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/Samonyz/wdtt-vpn-installer/main/vps-install.sh | bash
   ```

Это та же логика установки, что и в `install.sh`, только выполняется локально на VPS, а не по SSH с твоей машины — вообще никаких инструментов на клиенте не нужно.

## Android-приложение

1. Установи APK с [релизов](https://github.com/amurcanov/proxy-turn-vk-android/releases/latest) — `WDTT-arm64-v8a.apk` для большинства телефонов.
2. Только вкладка **Tunnel**. **Deploy** не трогать — она просит root/SSH-доступ к VPS прямо из приложения; этот репозиторий разворачивает сервер вручную.
3. Заполни: Server IP, VK hash (из ссылки на звонок `vk.com/call/join/<hash>`, не завершай звонок кнопкой "для всех"), Password, thread count 4–9.
4. Connect. Капча VK, если появится, решается во встроенном WebView.

Исключи WDTT из оптимизации батареи Android — иначе сервис убьётся в простое.

## iOS-приложение

Родного порта WDTT нет, но [anton48/vk-turn-proxy-ios](https://github.com/anton48/vk-turn-proxy-ios) активно поддерживается и говорит на том же протоколе, что и `wdtt-server` (режим **SRTP-WRAP-A**) — отдельный сервер настраивать не надо.

1. Установи через [TestFlight](https://testflight.apple.com/join/ANm6cmDv), либо сам подпиши IPA из [Releases](https://github.com/anton48/vk-turn-proxy-ios/releases) (при самоподписи режутся статистика/сохранение профилей/логи).
2. Добавь сервер: режим **SRTP-WRAP-A**, Proxy server = `<ip_vps>:56000`.
3. VK Call Link — тот же формат, что и в Android (`vk.ru/call/join/<hash>`).
4. Включи **VK Account Auth** для одноразового входа через WebView вместо анонимного режима — так капча VK не всплывает.
5. Заполни секцию WireGuard (private/public key, tunnel address, DNS) как обычно.

Apple выпилила приложения VK из App Store в июне 2026 — гарантий, что это останется в TestFlight навсегда, нет.

## Что где на сервере

| | |
|---|---|
| Сервис | `wdtt.service` (systemd) |
| Бинарник | `/usr/local/bin/wdtt-server` |
| Конфиг | `/etc/wdtt/` |
| Порты | `56000/udp` (DTLS), `56001/udp` (внутренний WireGuard) |
| Подсеть клиентов | `10.66.66.0/24` |
| Логи | `journalctl -u wdtt -f` |

Флаги `wdtt-server`: `-listen`, `-wg-port`, `-config-dir`, `-password`, `-dns`, `-bot-token`, `-admin`.

## Доверие к SSH-хосту

paramiko использует `AutoAddPolicy` — принимает любой ключ хоста, ничего не сохраняет на диск. Не нужен `known_hosts`, но и нет проверки смены ключа между запусками. Сознательный компромисс для сценария "это мой собственный VPS", не полноценный TOFU.

## Лицензии

Этот репозиторий (`install.sh`, `install.py`, `install_gui.py`, `installer_core.py`, `assets/wdtt-install-gui.exe`) — MIT, см. `LICENSE`. Кода WDTT не содержит, только скачивает официальный релиз во время установки.

Сам WDTT — GPL-3.0 (`assets/LICENSE-WDTT-GPL-3.0`), исходники: https://github.com/amurcanov/proxy-turn-vk-android

## Безопасность

- Пароль сервера и root-пароль VPS никогда не попадают в этот репозиторий.
- Вкладка **Deploy** в приложении принципиально не используется — не стоит отдавать root-доступ к VPS стороннему Android-приложению.

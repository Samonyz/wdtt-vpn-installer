*English | [Русский](README.md)*

# wdtt-vpn-installer

Cross-platform installer for [WDTT](https://github.com/amurcanov/proxy-turn-vk-android) — a VPN that tunnels through VK's TURN servers, disguised as a video call, to get past mobile-carrier blocking/throttling (e.g. Russia's white-list-only mobile internet).

Deploys the WDTT server on your own VPS. Nothing is cached locally: every run pulls the current official release straight onto the VPS over SSH.

```
Phone (WDTT app, VpnService)
  → local WireGuard
  → RTP/DTLS (disguised as a VK call)
  → VK TURN relay
  → wdtt-server on your VPS (56000/udp)
  → internal WireGuard (56001/udp)
  → internet
```

## Contents

- [Quick start](#quick-start)
- [No local install: Secure Shell + one-liner](#no-local-install-secure-shell--one-liner)
- [Android app](#android-app)
- [iOS app](#ios-app)
- [Server layout](#server-layout)
- [Host key trust](#host-key-trust)
- [Licensing](#licensing)
- [Security](#security)

## Quick start

| Platform | Run |
|---|---|
| Windows | `assets/wdtt-install-gui.exe` |
| Linux / macOS | `./install.sh` |

```bash
./install.sh                                   # interactive menu
./install.sh install   <vps_ip> [user] [port]
./install.sh uninstall <vps_ip> [user] [port]
./install.sh status    <vps_ip> [user] [port]
```

`install` checks for port conflicts (56000/56001), generates a random server password, fetches the latest WDTT release onto the VPS, and runs its installer. `uninstall` removes the service, binary, `/etc/wdtt`, and the iptables rules it added. The password is printed once at the end and never written to disk.

The Windows GUI (`install_gui.py` → PyInstaller) does the same over the same shared `installer_core.py`, using [paramiko](https://www.paramiko.org/) — a pure-Python SSH client, so OpenSSH isn't required on the machine at all.

Build it yourself instead of trusting the binary:
```powershell
pip install paramiko pyinstaller
pyinstaller --onefile --windowed --name wdtt-install-gui install_gui.py
```

## No local install: Secure Shell + one-liner

Works on any OS with Chrome/Chromium, nothing to download beyond the extension:

1. Install [Secure Shell](https://chromewebstore.google.com/detail/secure-shell/iodihamcpbpeioajjeobimgagajmlibd) — Google's own SSH client extension (OpenSSH compiled to WebAssembly, connects straight to your VPS's sshd, no relay involved).
2. Connect: `chrome-extension://iodihamcpbpeioajjeobimgagajmlibd/html/nassh.html#root@<your-vps-ip>` (or just open the extension and enter it yourself). Your SSH password is typed into the terminal, not into any webpage.
3. Once connected, run:
   ```bash
   curl -fsSL https://raw.githubusercontent.com/Samonyz/wdtt-vpn-installer/main/vps-install.sh | bash
   ```

This runs the same install logic as `install.sh`, just locally on the VPS instead of over SSH from your machine — no client-side tooling needed at all.

## Android app

1. Install the APK from [releases](https://github.com/amurcanov/proxy-turn-vk-android/releases/latest) — `WDTT-arm64-v8a.apk` for most phones.
2. **Tunnel** tab only. Skip **Deploy** — it wants root SSH access to your VPS from inside the app; this repo deploys manually instead.
3. Fill in: Server IP, VK hash (from a call invite link `vk.com/call/join/<hash>`, don't end it with "end for everyone"), Password, thread count 4–9.
4. Connect. Captcha, if VK asks for one, is solved in an in-app WebView.

Exclude WDTT from Android's battery optimization — otherwise the service gets killed when idle.

## iOS app

No native WDTT port, but [anton48/vk-turn-proxy-ios](https://github.com/anton48/vk-turn-proxy-ios) is actively maintained and speaks the same protocol as `wdtt-server` (mode **SRTP-WRAP-A**) — no extra server setup needed.

1. Install via [TestFlight](https://testflight.apple.com/join/ANm6cmDv), or self-sign the IPA from [Releases](https://github.com/anton48/vk-turn-proxy-ios/releases) (self-signing disables stats/profile-saving/logging).
2. Add a server: mode **SRTP-WRAP-A**, Proxy server = `<vps_ip>:56000`.
3. VK Call Link — same format as Android (`vk.ru/call/join/<hash>`).
4. Enable **VK Account Auth** for a one-time WebView login instead of anonymous mode — avoids VK's captcha.
5. Fill in the WireGuard section (private/public key, tunnel address, DNS) as usual.

Apple pulled VK's own apps from the App Store in June 2026 — no guarantee this stays on TestFlight indefinitely.

## Server layout

| | |
|---|---|
| Service | `wdtt.service` (systemd) |
| Binary | `/usr/local/bin/wdtt-server` |
| Config | `/etc/wdtt/` |
| Ports | `56000/udp` (DTLS), `56001/udp` (internal WireGuard) |
| Client subnet | `10.66.66.0/24` |
| Logs | `journalctl -u wdtt -f` |

`wdtt-server` flags: `-listen`, `-wg-port`, `-config-dir`, `-password`, `-dns`, `-bot-token`, `-admin`.

## Host key trust

paramiko uses `AutoAddPolicy` — accepts any host key, doesn't persist to disk. No `known_hosts` needed, but also no detection of a host key changing between runs. Deliberate tradeoff for "it's my own VPS" use, not full TOFU.

## Licensing

This repo (`install.sh`, `install.py`, `install_gui.py`, `installer_core.py`, `assets/wdtt-install-gui.exe`) is MIT — see `LICENSE`. It contains no WDTT code, only downloads WDTT's official release at install time.

WDTT itself is GPL-3.0 (`assets/LICENSE-WDTT-GPL-3.0`), source: https://github.com/amurcanov/proxy-turn-vk-android

## Security

- Server password and VPS root password are never written to this repo.
- The app's **Deploy** tab is intentionally unused — don't hand root access to your VPS to a third-party Android app.

#!/usr/bin/env python3
"""
GUI-версия установщика WDTT VPN сервера (tkinter, входит в стандартную
поставку Python — доп. зависимостей кроме paramiko не требует).
"""

import queue
import sys
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk
from typing import Optional

if sys.platform == "win32":
    import os

    os.system("chcp 65001 > nul")

try:
    from installer_core import InstallError, install, uninstall
except ImportError:
    import tkinter.messagebox as mb

    root = tk.Tk()
    root.withdraw()
    mb.showerror("Ошибка", "Не найден installer_core.py — должен лежать рядом с install_gui.py")
    sys.exit(1)


# Windows-виртуальные коды физических клавиш (не зависят от раскладки).
# Без этого Ctrl+V/C/X/A не работают, если активна русская раскладка —
# стандартные tkinter-биндинги завязаны на keysym, а с кириллицей вместо
# 'v' прилетает совсем другой keysym.
_VK_V, _VK_C, _VK_X, _VK_A = 86, 67, 88, 65


def _enable_clipboard_shortcuts(root: tk.Tk) -> None:
    def handler(event: "tk.Event"):
        ctrl_held = bool(event.state & 0x0004)
        if not ctrl_held:
            return None
        widget = event.widget
        keycode = event.keycode
        if keycode == _VK_V:
            try:
                widget.event_generate("<<Paste>>")
            except tk.TclError:
                pass
            return "break"
        if keycode == _VK_C:
            widget.event_generate("<<Copy>>")
            return "break"
        if keycode == _VK_X:
            widget.event_generate("<<Cut>>")
            return "break"
        if keycode == _VK_A:
            if isinstance(widget, (tk.Entry, ttk.Entry)):
                widget.selection_range(0, "end")
                return "break"
            if isinstance(widget, tk.Text):
                widget.tag_add("sel", "1.0", "end")
                return "break"
        return None

    root.bind_all("<Control-KeyPress>", handler)


class InstallerApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("WDTT VPN — установка сервера")
        self.root.geometry("640x560")
        self.root.minsize(560, 460)

        _enable_clipboard_shortcuts(self.root)

        self.log_queue: "queue.Queue[str]" = queue.Queue()
        self.confirm_event: Optional[threading.Event] = None
        self.confirm_result = False
        self.worker: Optional[threading.Thread] = None

        pad = {"padx": 8, "pady": 4}

        form = ttk.Frame(root)
        form.pack(fill="x", **pad)

        ttk.Label(form, text="IP или домен VPS:").grid(row=0, column=0, sticky="w", **pad)
        self.ip_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.ip_var, width=30).grid(row=0, column=1, sticky="we", **pad)

        ttk.Label(form, text="SSH-пользователь:").grid(row=1, column=0, sticky="w", **pad)
        self.user_var = tk.StringVar(value="root")
        ttk.Entry(form, textvariable=self.user_var, width=30).grid(row=1, column=1, sticky="we", **pad)

        ttk.Label(form, text="SSH-порт:").grid(row=2, column=0, sticky="w", **pad)
        self.port_var = tk.StringVar(value="22")
        ttk.Entry(form, textvariable=self.port_var, width=30).grid(row=2, column=1, sticky="we", **pad)

        ttk.Label(form, text="Пароль SSH:").grid(row=3, column=0, sticky="w", **pad)
        self.password_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.password_var, width=30, show="•").grid(
            row=3, column=1, sticky="we", **pad
        )

        form.columnconfigure(1, weight=1)

        btn_frame = ttk.Frame(root)
        btn_frame.pack(pady=(4, 8))
        self.install_btn = ttk.Button(btn_frame, text="Установить", command=self.on_install)
        self.install_btn.pack(side="left", padx=4)
        self.uninstall_btn = ttk.Button(
            btn_frame, text="Удалить с сервера", command=self.on_uninstall
        )
        self.uninstall_btn.pack(side="left", padx=4)

        ttk.Label(root, text="Лог:").pack(anchor="w", padx=8)
        self.log_widget = scrolledtext.ScrolledText(root, height=18, state="disabled", font=("Consolas", 9))
        self.log_widget.pack(fill="both", expand=True, padx=8, pady=(0, 8))

        result_frame = ttk.LabelFrame(root, text="Результат установки")
        result_frame.pack(fill="x", padx=8, pady=(0, 8))

        ttk.Label(result_frame, text="Server IP:").grid(row=0, column=0, sticky="w", padx=6, pady=4)
        self.result_ip_var = tk.StringVar(value="—")
        ttk.Entry(result_frame, textvariable=self.result_ip_var, state="readonly", width=25).grid(
            row=0, column=1, sticky="we", padx=6, pady=4
        )

        ttk.Label(result_frame, text="Password:").grid(row=1, column=0, sticky="w", padx=6, pady=4)
        self.result_pass_var = tk.StringVar(value="—")
        ttk.Entry(result_frame, textvariable=self.result_pass_var, state="readonly", width=25).grid(
            row=1, column=1, sticky="we", padx=6, pady=4
        )

        self.copy_btn = ttk.Button(
            result_frame, text="Скопировать пароль", command=self.copy_password, state="disabled"
        )
        self.copy_btn.grid(row=0, column=2, rowspan=2, padx=6, pady=4)

        result_frame.columnconfigure(1, weight=1)

        self.root.after(100, self._poll_log_queue)

    # ---- общие утилиты ----------------------------------------------------

    def log(self, line: str) -> None:
        self.log_queue.put(line)

    def _poll_log_queue(self) -> None:
        try:
            while True:
                line = self.log_queue.get_nowait()
                self.log_widget.configure(state="normal")
                self.log_widget.insert("end", line + "\n")
                self.log_widget.see("end")
                self.log_widget.configure(state="disabled")
        except queue.Empty:
            pass
        self.root.after(100, self._poll_log_queue)

    def _read_connection_fields(self) -> Optional[tuple]:
        vps_ip = self.ip_var.get().strip()
        ssh_user = self.user_var.get().strip() or "root"
        ssh_port_raw = self.port_var.get().strip() or "22"
        ssh_password = self.password_var.get()

        if not vps_ip:
            messagebox.showwarning("Не хватает данных", "Укажи IP или домен VPS.")
            return None
        try:
            ssh_port = int(ssh_port_raw)
        except ValueError:
            messagebox.showwarning("Неверный порт", "SSH-порт должен быть числом.")
            return None
        if not ssh_password:
            messagebox.showwarning("Не хватает данных", "Укажи пароль SSH.")
            return None
        return vps_ip, ssh_user, ssh_port, ssh_password

    def _set_busy(self, busy: bool) -> None:
        state = "disabled" if busy else "normal"
        self.install_btn.configure(state=state)
        self.uninstall_btn.configure(state=state)

    def _clear_log(self) -> None:
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", "end")
        self.log_widget.configure(state="disabled")

    def copy_password(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.result_pass_var.get())
        messagebox.showinfo("Скопировано", "Пароль скопирован в буфер обмена.")

    # ---- установка ---------------------------------------------------------

    def confirm_busy_ports(self, busy: str) -> bool:
        """Вызывается из воркер-потока — блокирует его, пока пользователь не ответит в диалоге."""
        self.confirm_event = threading.Event()
        self.root.after(0, self._show_confirm_dialog, busy)
        self.confirm_event.wait()
        return self.confirm_result

    def _show_confirm_dialog(self, busy: str) -> None:
        self.confirm_result = messagebox.askyesno(
            "Порты заняты",
            f"На VPS уже что-то слушает нужные порты:\n\n{busy}\n\n"
            "Продолжить установку поверх (может конфликтовать)?",
        )
        if self.confirm_event:
            self.confirm_event.set()

    def on_install(self) -> None:
        fields = self._read_connection_fields()
        if fields is None:
            return
        vps_ip, ssh_user, ssh_port, ssh_password = fields

        self._set_busy(True)
        self.copy_btn.configure(state="disabled")
        self.result_ip_var.set("—")
        self.result_pass_var.set("—")
        self._clear_log()

        self.worker = threading.Thread(
            target=self._run_install,
            args=(vps_ip, ssh_user, ssh_port, ssh_password),
            daemon=True,
        )
        self.worker.start()

    def _run_install(self, vps_ip: str, ssh_user: str, ssh_port: int, ssh_password: str) -> None:
        try:
            wdtt_password = install(
                vps_ip=vps_ip,
                ssh_user=ssh_user,
                ssh_port=ssh_port,
                ssh_password=ssh_password,
                log=self.log,
                confirm_busy_ports=self.confirm_busy_ports,
            )
        except InstallError as e:
            self.log(f"\n✗ {e}")
            self.root.after(0, lambda: messagebox.showerror("Ошибка установки", str(e)))
        except Exception as e:  # noqa: BLE001 — показываем любую неожиданную ошибку пользователю
            self.log(f"\n✗ Неожиданная ошибка: {e}")
            self.root.after(0, lambda: messagebox.showerror("Ошибка установки", str(e)))
        else:
            self.log("\n✅ Готово.")
            self.root.after(0, lambda: self._show_install_result(vps_ip, wdtt_password))
        finally:
            self.root.after(0, lambda: self._set_busy(False))

    def _show_install_result(self, vps_ip: str, wdtt_password: str) -> None:
        self.result_ip_var.set(vps_ip)
        self.result_pass_var.set(wdtt_password)
        self.copy_btn.configure(state="normal")
        messagebox.showinfo(
            "Готово",
            "Сервер установлен. IP и пароль показаны внизу окна — "
            "введи их во вкладке Tunnel приложения WDTT на телефоне.\n\n"
            "Пароль нигде не сохранён — скопируй его сейчас в менеджер паролей.",
        )

    # ---- удаление -----------------------------------------------------------

    def on_uninstall(self) -> None:
        fields = self._read_connection_fields()
        if fields is None:
            return
        vps_ip, ssh_user, ssh_port, ssh_password = fields

        confirmed = messagebox.askyesno(
            "Удалить WDTT с сервера?",
            f"Это полностью снесёт WDTT на {vps_ip}: сервис, бинарник, systemd-юнит, "
            "конфиг /etc/wdtt (включая сохранённые пароли) и связанные правила firewall.\n\n"
            "Действие необратимо. Продолжить?",
            icon="warning",
        )
        if not confirmed:
            return

        self._set_busy(True)
        self._clear_log()

        self.worker = threading.Thread(
            target=self._run_uninstall,
            args=(vps_ip, ssh_user, ssh_port, ssh_password),
            daemon=True,
        )
        self.worker.start()

    def _run_uninstall(self, vps_ip: str, ssh_user: str, ssh_port: int, ssh_password: str) -> None:
        try:
            uninstall(
                vps_ip=vps_ip,
                ssh_user=ssh_user,
                ssh_port=ssh_port,
                ssh_password=ssh_password,
                log=self.log,
            )
        except InstallError as e:
            self.log(f"\n✗ {e}")
            self.root.after(0, lambda: messagebox.showerror("Ошибка удаления", str(e)))
        except Exception as e:  # noqa: BLE001
            self.log(f"\n✗ Неожиданная ошибка: {e}")
            self.root.after(0, lambda: messagebox.showerror("Ошибка удаления", str(e)))
        else:
            self.log("\n✅ WDTT полностью удалён с сервера.")
            self.result_ip_var.set("—")
            self.result_pass_var.set("—")
            self.root.after(
                0, lambda: messagebox.showinfo("Готово", f"WDTT удалён с {vps_ip}.")
            )
        finally:
            self.root.after(0, lambda: self._set_busy(False))
            self.root.after(0, lambda: self.copy_btn.configure(state="disabled"))


def main() -> None:
    root = tk.Tk()
    InstallerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

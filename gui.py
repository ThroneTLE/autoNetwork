import logging
import os
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

if sys.platform == "win32":
    import winreg
else:
    winreg = None

from auto_login import (
    DEFAULT_CONFIG,
    do_login_playwright,
    get_data_dir,
    is_online,
    load_config,
    save_config,
    set_data_dir,
)

SCRIPT_DIR = (
    os.path.dirname(sys.executable)
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)

REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "CampusNetworkAutoLogin"
LINUX_SERVICE_NAME = "campus-net-auto-login.service"

COLORS = {
    "bg": "#f4efe6",
    "panel": "#fffaf2",
    "panel_alt": "#efe5d6",
    "text": "#1f1a17",
    "muted": "#6c6258",
    "accent": "#0d6e6e",
    "success": "#1f8a4c",
    "danger": "#b54a34",
    "warning": "#b67721",
    "border": "#d8c9b6",
}


def create_tray_image():
    from PIL import Image, ImageDraw

    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((6, 6, 58, 58), radius=18, fill=COLORS["accent"])
    draw.ellipse((18, 18, 46, 46), fill="#f9f3ea")
    draw.ellipse((26, 26, 38, 38), fill=COLORS["accent"])
    return image


class TextHandler(logging.Handler):
    def __init__(self, text_widget):
        super().__init__()
        self.text_widget = text_widget

    def emit(self, record):
        message = self.format(record)

        def append():
            self.text_widget.configure(state="normal")
            self.text_widget.insert(tk.END, message + "\n")
            self.text_widget.configure(state="disabled")
            self.text_widget.yview(tk.END)

        self.text_widget.after(0, append)


class AutoLoginApp:
    def __init__(self, root: tk.Tk, start_hidden: bool = False):
        self.root = root
        self.start_hidden = start_hidden
        self.config = load_config()
        self.is_logging_in = False
        self.reconnect_thread_running = False
        self.tray_icon = None

        self.root.title("校园网自动登录")
        self.root.geometry("920x660")
        self.root.minsize(860, 620)
        self.root.configure(bg=COLORS["bg"])

        self.apply_styles()
        self.build_layout()
        self.setup_logger()
        self.load_form_values()

        self.auto_start_var.set(self.check_auto_start())
        self.auto_reconnect_var.set(bool(self.config.get("auto_reconnect", False)))
        self.refresh_summary()

        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.check_network_status()

        if self.auto_reconnect_var.get():
            self.toggle_auto_reconnect(startup=True)

        threading.Thread(target=self.setup_tray, daemon=True).start()

        if self.start_hidden:
            self.root.withdraw()
            self.root.after(120, self._silent_startup)

    def apply_styles(self):
        style = ttk.Style()
        style.theme_use("clam")

        style.configure("App.TFrame", background=COLORS["bg"])
        style.configure("Panel.TFrame", background=COLORS["panel"])
        style.configure(
            "HeroTitle.TLabel",
            background=COLORS["accent"],
            foreground="#f9f3ea",
            font=("Microsoft YaHei UI", 22, "bold"),
        )
        style.configure(
            "HeroSub.TLabel",
            background=COLORS["accent"],
            foreground="#d7efee",
            font=("Microsoft YaHei UI", 10),
        )
        style.configure(
            "CardTitle.TLabel",
            background=COLORS["panel"],
            foreground=COLORS["text"],
            font=("Microsoft YaHei UI", 11, "bold"),
        )
        style.configure(
            "Body.TLabel",
            background=COLORS["panel"],
            foreground=COLORS["text"],
            font=("Microsoft YaHei UI", 10),
        )
        style.configure(
            "Muted.TLabel",
            background=COLORS["panel"],
            foreground=COLORS["muted"],
            font=("Microsoft YaHei UI", 9),
        )
        style.configure(
            "Accent.TButton",
            font=("Microsoft YaHei UI", 10, "bold"),
            padding=(16, 10),
            background=COLORS["accent"],
            foreground="#ffffff",
            borderwidth=0,
        )
        style.map(
            "Accent.TButton",
            background=[("active", "#0a5c5c"), ("disabled", "#8fb8b8")],
            foreground=[("disabled", "#f4f4f4")],
        )
        style.configure(
            "Ghost.TButton",
            font=("Microsoft YaHei UI", 10),
            padding=(14, 9),
            background=COLORS["panel_alt"],
            foreground=COLORS["text"],
            borderwidth=0,
        )
        style.map("Ghost.TButton", background=[("active", "#e4d7c5")])
        style.configure(
            "App.TCheckbutton",
            background=COLORS["panel"],
            foreground=COLORS["text"],
            font=("Microsoft YaHei UI", 10),
        )
        style.configure(
            "App.TEntry",
            fieldbackground="#fffdf9",
            foreground=COLORS["text"],
            padding=8,
            bordercolor=COLORS["border"],
            lightcolor=COLORS["border"],
            darkcolor=COLORS["border"],
        )

    def build_layout(self):
        container = ttk.Frame(self.root, style="App.TFrame", padding=20)
        container.pack(fill=tk.BOTH, expand=True)
        container.columnconfigure(0, weight=7)
        container.columnconfigure(1, weight=5)
        container.rowconfigure(2, weight=1)

        hero = tk.Frame(container, bg=COLORS["accent"], highlightthickness=0)
        hero.grid(row=0, column=0, columnspan=2, sticky="nsew", pady=(0, 18))
        hero.columnconfigure(0, weight=1)

        ttk.Label(hero, text="校园网自动登录", style="HeroTitle.TLabel").grid(
            row=0, column=0, sticky="w", padx=24, pady=(18, 4)
        )
        ttk.Label(
            hero,
            text="账号配置、断网守护、托盘驻留与强制测试都在一个界面。",
            style="HeroSub.TLabel",
        ).grid(row=1, column=0, sticky="w", padx=24, pady=(0, 18))

        self.status_pill = tk.Label(
            hero,
            text="状态检测中",
            bg="#f9f3ea",
            fg=COLORS["accent"],
            padx=14,
            pady=8,
            font=("Microsoft YaHei UI", 10, "bold"),
        )
        self.status_pill.grid(row=0, column=1, rowspan=2, padx=24, pady=18, sticky="e")

        left_panel = tk.Frame(
            container,
            bg=COLORS["panel"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        left_panel.grid(row=1, column=0, rowspan=2, sticky="nsew", padx=(0, 10))
        left_panel.columnconfigure(0, weight=1)
        left_panel.rowconfigure(1, weight=1)

        right_panel = tk.Frame(
            container,
            bg=COLORS["panel"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        right_panel.grid(row=1, column=1, sticky="nsew")
        right_panel.columnconfigure(0, weight=1)

        account_card = ttk.Frame(left_panel, style="Panel.TFrame", padding=20)
        account_card.grid(row=0, column=0, sticky="ew")
        account_card.columnconfigure(0, weight=1)
        account_card.columnconfigure(1, weight=1)

        ttk.Label(account_card, text="账号配置", style="CardTitle.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        ttk.Label(
            account_card,
            text="Force Test 会忽略“已联网”判断，强制走校园网认证页流程。",
            style="Muted.TLabel",
        ).grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 16))

        ttk.Label(account_card, text="账号", style="Body.TLabel").grid(
            row=2, column=0, sticky="w", pady=(0, 6)
        )
        ttk.Label(account_card, text="密码", style="Body.TLabel").grid(
            row=2, column=1, sticky="w", pady=(0, 6)
        )

        self.username_entry = ttk.Entry(account_card, style="App.TEntry")
        self.username_entry.grid(row=3, column=0, sticky="ew", padx=(0, 10))
        self.password_entry = ttk.Entry(account_card, show="*", style="App.TEntry")
        self.password_entry.grid(row=3, column=1, sticky="ew")

        ttk.Label(account_card, text="在线检测地址", style="Body.TLabel").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(16, 6)
        )
        self.check_url_entry = ttk.Entry(account_card, style="App.TEntry")
        self.check_url_entry.grid(row=5, column=0, columnspan=2, sticky="ew")

        ttk.Label(account_card, text="网卡关键字(可选)", style="Body.TLabel").grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(12, 6)
        )
        self.interface_hint_entry = ttk.Entry(account_card, style="App.TEntry")
        self.interface_hint_entry.grid(row=7, column=0, columnspan=2, sticky="ew")

        action_bar = ttk.Frame(account_card, style="Panel.TFrame")
        action_bar.grid(row=8, column=0, columnspan=2, sticky="ew", pady=(18, 0))
        for index in range(4):
            action_bar.columnconfigure(index, weight=1)

        self.login_btn = ttk.Button(
            action_bar, text="立即登录", style="Accent.TButton", command=self.manual_login
        )
        self.login_btn.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.force_test_btn = ttk.Button(
            action_bar,
            text="Force Test",
            style="Ghost.TButton",
            command=lambda: self.manual_login(force=True),
        )
        self.force_test_btn.grid(row=0, column=1, sticky="ew", padx=4)

        ttk.Button(
            action_bar, text="保存配置", style="Ghost.TButton", command=self.save_form_config
        ).grid(row=0, column=2, sticky="ew", padx=4)

        ttk.Button(
            action_bar, text="检测网络", style="Ghost.TButton", command=self.check_network_status
        ).grid(row=0, column=3, sticky="ew", padx=(8, 0))

        log_card = ttk.Frame(left_panel, style="Panel.TFrame", padding=(20, 0, 20, 20))
        log_card.grid(row=1, column=0, sticky="nsew")
        log_card.columnconfigure(0, weight=1)
        log_card.rowconfigure(1, weight=1)

        ttk.Label(log_card, text="运行日志", style="CardTitle.TLabel").grid(
            row=0, column=0, sticky="w", pady=(16, 10)
        )

        self.log_text = scrolledtext.ScrolledText(
            log_card,
            height=18,
            wrap=tk.WORD,
            state="disabled",
            font=("Consolas", 10),
            bg="#fffdf9",
            fg=COLORS["text"],
            insertbackground=COLORS["text"],
            relief="flat",
            padx=10,
            pady=10,
        )
        self.log_text.grid(row=1, column=0, sticky="nsew")

        settings_card = ttk.Frame(right_panel, style="Panel.TFrame", padding=20)
        settings_card.grid(row=0, column=0, sticky="ew")
        settings_card.columnconfigure(0, weight=1)

        ttk.Label(settings_card, text="运行设置", style="CardTitle.TLabel").grid(
            row=0, column=0, sticky="w"
        )

        self.auto_start_var = tk.BooleanVar()
        self.auto_reconnect_var = tk.BooleanVar()

        ttk.Checkbutton(
            settings_card,
            text="开机自动启动",
            variable=self.auto_start_var,
            command=self.toggle_auto_start,
            style="App.TCheckbutton",
        ).grid(row=1, column=0, sticky="w", pady=4)

        ttk.Checkbutton(
            settings_card,
            text="断网自动重连",
            variable=self.auto_reconnect_var,
            command=self.toggle_auto_reconnect,
            style="App.TCheckbutton",
        ).grid(row=2, column=0, sticky="w", pady=4)

        # 数据目录显示
        dir_frame = ttk.Frame(settings_card, style="Panel.TFrame")
        dir_frame.grid(row=3, column=0, sticky="ew", pady=(12, 0))
        dir_frame.columnconfigure(0, weight=1)

        ttk.Label(dir_frame, text="数据存储目录", style="Body.TLabel").grid(
            row=0, column=0, sticky="w"
        )
        self.data_dir_label = tk.Label(
            dir_frame,
            text=get_data_dir(),
            bg=COLORS["panel"],
            fg=COLORS["muted"],
            font=("Microsoft YaHei UI", 8),
            anchor="w",
            wraplength=220,
        )
        self.data_dir_label.grid(row=1, column=0, sticky="ew", pady=(2, 4))

        dir_btn_frame = ttk.Frame(dir_frame, style="Panel.TFrame")
        dir_btn_frame.grid(row=2, column=0, sticky="ew")
        dir_btn_frame.columnconfigure(0, weight=1)
        dir_btn_frame.columnconfigure(1, weight=1)

        ttk.Button(
            dir_btn_frame, text="更改目录", style="Ghost.TButton",
            command=self.change_data_dir
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ttk.Button(
            dir_btn_frame, text="打开目录", style="Ghost.TButton",
            command=self.open_data_dir
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

        summary_card = tk.Frame(
            right_panel,
            bg=COLORS["panel_alt"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=18,
            pady=18,
        )
        summary_card.grid(row=1, column=0, sticky="nsew", pady=(10, 0))
        summary_card.columnconfigure(0, weight=1)

        tk.Label(
            summary_card,
            text="当前配置概览",
            bg=COLORS["panel_alt"],
            fg=COLORS["text"],
            font=("Microsoft YaHei UI", 11, "bold"),
        ).grid(row=0, column=0, sticky="w")

        self.summary_label = tk.Label(
            summary_card,
            text="",
            justify="left",
            anchor="nw",
            bg=COLORS["panel_alt"],
            fg=COLORS["muted"],
            font=("Microsoft YaHei UI", 9),
        )
        self.summary_label.grid(row=1, column=0, sticky="nsew", pady=(10, 0))

    def setup_logger(self):
        self.logger = logging.getLogger("GUILogger")
        self.logger.setLevel(logging.INFO)
        self.logger.handlers.clear()
        self.logger.propagate = False

        formatter = logging.Formatter(
            "[%(asctime)s] %(levelname)-7s %(message)s", datefmt="%H:%M:%S"
        )

        ui_handler = TextHandler(self.log_text)
        ui_handler.setFormatter(formatter)
        self.logger.addHandler(ui_handler)

        file_handler = logging.FileHandler(
            os.path.join(get_data_dir(), "auto_login.log"), encoding="utf-8"
        )
        file_handler.setFormatter(formatter)
        self.logger.addHandler(file_handler)

        self.logger.info("界面初始化完成。")

    def load_form_values(self):
        self.username_entry.delete(0, tk.END)
        self.username_entry.insert(0, self.config.get("username", ""))
        self.password_entry.delete(0, tk.END)
        self.password_entry.insert(0, self.config.get("password", ""))
        self.check_url_entry.delete(0, tk.END)
        self.check_url_entry.insert(0, self.config.get("check_url", DEFAULT_CONFIG["check_url"]))
        self.interface_hint_entry.delete(0, tk.END)
        self.interface_hint_entry.insert(0, self.config.get("interface_hint", ""))

    def refresh_summary(self):
        summary = (
            f"账号: {self.config.get('username') or '未填写'}\n"
            f"最大重试: {self.config.get('max_retries', DEFAULT_CONFIG['max_retries'])} 次\n"
            f"重试间隔: {self.config.get('retry_delay', DEFAULT_CONFIG['retry_delay'])} 秒\n"
            f"浏览器通道: {self.config.get('browser_channel', DEFAULT_CONFIG['browser_channel'])}\n"
            f"网卡关键字: {self.config.get('interface_hint') or '自动'}\n"
            f"无头模式: {'开启' if self.config.get('headless', True) else '关闭'}\n"
            f"断网重连: {'开启' if self.config.get('auto_reconnect') else '关闭'}\n"
            f"数据目录: {get_data_dir()}"
        )
        self.summary_label.config(text=summary)

    def set_status(self, text: str, fg: str, bg: str = "#f9f3ea"):
        self.root.after(0, lambda: self.status_pill.config(text=text, fg=fg, bg=bg))

    def save_form_config(self, quiet: bool = False) -> bool:
        username = self.username_entry.get().strip()
        password = self.password_entry.get().strip()
        check_url = self.check_url_entry.get().strip() or DEFAULT_CONFIG["check_url"]
        interface_hint = self.interface_hint_entry.get().strip()

        if not username or not password:
            if not quiet:
                messagebox.showwarning("提示", "请先填写账号和密码。")
            return False

        self.config["username"] = username
        self.config["password"] = password
        self.config["check_url"] = check_url
        self.config["interface_hint"] = interface_hint
        self.config["auto_reconnect"] = bool(self.auto_reconnect_var.get())
        save_config(self.config)
        self.refresh_summary()

        if not quiet:
            self.logger.info("配置已保存。")
            messagebox.showinfo("成功", "配置已保存。")
        return True

    def change_data_dir(self):
        """让用户选择新的数据存储目录，迁移现有数据。"""
        old_dir = get_data_dir()
        new_dir = filedialog.askdirectory(
            title="选择数据存储目录",
            initialdir=old_dir,
        )
        if not new_dir or os.path.normcase(os.path.normpath(new_dir)) == os.path.normcase(os.path.normpath(old_dir)):
            return

        # 迁移已有数据文件
        files_to_migrate = ["config.json", "config.template.json", "auto_login.log"]
        for fname in files_to_migrate:
            src = os.path.join(old_dir, fname)
            dst = os.path.join(new_dir, fname)
            if os.path.exists(src) and not os.path.exists(dst):
                try:
                    import shutil
                    shutil.copy2(src, dst)
                except Exception:
                    pass

        set_data_dir(new_dir)
        self.data_dir_label.config(text=new_dir)
        self.refresh_summary()

        # 如果开机自启已开启，更新自启动命令中的 --data-dir
        if self.auto_start_var.get():
            self.toggle_auto_start()  # 重新写入带新路径的命令
            self.auto_start_var.set(True)
            self.toggle_auto_start()

        self.logger.info("数据目录已更改为: %s", new_dir)
        messagebox.showinfo("成功", f"数据目录已更改为:\n{new_dir}\n\n建议重启程序以确保所有组件使用新目录。")

    def check_network_status(self):
        def worker():
            self.set_status("检测网络中", COLORS["warning"])
            if is_online(self.config.get("check_url")):
                self.set_status("网络已连通", COLORS["success"], "#ebf7f0")
            else:
                self.set_status("需要重新认证", COLORS["danger"], "#fbebe7")

        threading.Thread(target=worker, daemon=True).start()

    def open_data_dir(self):
        data_dir = get_data_dir()
        try:
            if sys.platform == "win32":
                os.startfile(data_dir)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", data_dir])
            else:
                opener = shutil.which("xdg-open")
                if not opener:
                    raise RuntimeError("未找到 xdg-open")
                subprocess.Popen([opener, data_dir])
        except Exception as exc:
            self.logger.error("打开数据目录失败: %s", exc)
            messagebox.showerror("错误", f"打开数据目录失败: {exc}")

    def manual_login(self, force: bool = False):
        if self.is_logging_in:
            self.logger.warning("已有登录任务正在执行，请勿重复点击。")
            return

        if not self.save_form_config(quiet=True):
            messagebox.showwarning("提示", "请先填写完整的账号和密码。")
            return

        self.is_logging_in = True
        self.login_btn.config(state=tk.DISABLED)
        self.force_test_btn.config(state=tk.DISABLED)
        self.set_status("正在登录", COLORS["accent"], "#dff1f1")
        self.logger.info("=" * 40)
        if force:
            self.logger.info("Force test mode: skip online short-circuit check.")
        else:
            self.logger.info("开始执行登录任务。")

        def worker():
            try:
                success = False
                max_retries = max(1, int(self.config.get("max_retries", 5)))
                retry_delay = max(1, int(self.config.get("retry_delay", 2)))

                for attempt in range(1, max_retries + 1):
                    if not force and is_online(self.config.get("check_url")):
                        self.logger.info("网络已经连通，跳过登录。")
                        success = True
                        break

                    self.logger.info("第 %s/%s 次尝试登录。", attempt, max_retries)
                    if do_login_playwright(self.config, self.logger):
                        success = True
                        break
                    if attempt < max_retries:
                        time.sleep(retry_delay)

                if success:
                    self.logger.info("登录完成。")
                    self.set_status("登录成功", COLORS["success"], "#ebf7f0")
                else:
                    self.logger.error("多次尝试后仍未登录成功。")
                    self.set_status("登录失败", COLORS["danger"], "#fbebe7")
            except Exception as exc:
                self.logger.error("登录任务异常: %s", exc)
                self.set_status("登录异常", COLORS["danger"], "#fbebe7")
            finally:
                self.is_logging_in = False
                self.root.after(0, lambda: self.login_btn.config(state=tk.NORMAL))
                self.root.after(0, lambda: self.force_test_btn.config(state=tk.NORMAL))

        threading.Thread(target=worker, daemon=True).start()

    def check_auto_start(self) -> bool:
        if sys.platform != "win32":
            return self.check_linux_auto_start()

        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_READ)
            winreg.QueryValueEx(key, APP_NAME)
            winreg.CloseKey(key)
            return True
        except FileNotFoundError:
            return False

    def toggle_auto_start(self):
        if sys.platform != "win32":
            self.toggle_linux_auto_start()
            return

        if getattr(sys, "frozen", False):
            command = f'"{sys.executable}" --silent'
            # 如果数据目录不是 exe 同目录，传递 --data-dir 参数
            data_dir = get_data_dir()
            exe_dir = os.path.dirname(sys.executable)
            if os.path.normcase(os.path.normpath(data_dir)) != os.path.normcase(os.path.normpath(exe_dir)):
                command += f' --data-dir "{data_dir}"'
        else:
            command = f'"{sys.executable}" "{os.path.abspath(__file__)}" --silent'
            data_dir = get_data_dir()
            script_dir_local = os.path.dirname(os.path.abspath(__file__))
            if os.path.normcase(os.path.normpath(data_dir)) != os.path.normcase(os.path.normpath(script_dir_local)):
                command += f' --data-dir "{data_dir}"'

        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, REG_PATH, 0, winreg.KEY_SET_VALUE)
            if self.auto_start_var.get():
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, command)
                self.logger.info("已启用开机自启动。")
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
                self.logger.info("已关闭开机自启动。")
            winreg.CloseKey(key)
        except Exception as exc:
            self.logger.error("设置开机自启动失败: %s", exc)
            messagebox.showerror("错误", f"设置开机自启动失败: {exc}")
            self.auto_start_var.set(not self.auto_start_var.get())

    def check_linux_auto_start(self) -> bool:
        systemctl = shutil.which("systemctl")
        if not systemctl:
            return False
        try:
            for unit_name in (LINUX_SERVICE_NAME, LINUX_SERVICE_NAME.replace(".service", ".timer")):
                result = subprocess.run(
                    [systemctl, "--user", "is-enabled", unit_name],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if result.returncode == 0:
                    return True
            return False
        except Exception:
            return False

    def toggle_linux_auto_start(self):
        systemctl = shutil.which("systemctl")
        if not systemctl:
            messagebox.showerror("错误", "未找到 systemctl，无法设置 Linux 开机自启动。")
            self.auto_start_var.set(not self.auto_start_var.get())
            return

        enabled = self.auto_start_var.get()
        try:
            units = (LINUX_SERVICE_NAME, LINUX_SERVICE_NAME.replace(".service", ".timer"))
            for unit_name in units:
                command = [systemctl, "--user", "enable", unit_name]
                if not enabled:
                    command = [systemctl, "--user", "disable", "--now", unit_name]
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if result.returncode != 0:
                    detail = (result.stderr or result.stdout or "").strip()
                    raise RuntimeError(detail or " ".join(command))

            if enabled:
                subprocess.run(
                    [systemctl, "--user", "start", LINUX_SERVICE_NAME.replace(".service", ".timer")],
                    capture_output=True,
                    text=True,
                    check=False,
                )
            self.logger.info(
                "已%s Linux 开机自启动。",
                "启用" if enabled else "关闭",
            )
        except Exception as exc:
            self.logger.error("设置 Linux 开机自启动失败: %s", exc)
            messagebox.showerror(
                "错误",
                "设置 Linux 开机自启动失败。\n\n"
                "请先运行 install_ubuntu.sh 安装 systemd 用户服务。\n\n"
                f"详情: {exc}",
            )
            self.auto_start_var.set(not self.auto_start_var.get())

    def toggle_auto_reconnect(self, startup: bool = False):
        enabled = bool(self.auto_reconnect_var.get())
        self.config["auto_reconnect"] = enabled
        save_config(self.config)
        self.refresh_summary()

        if enabled and not self.reconnect_thread_running:
            self.reconnect_thread_running = True
            threading.Thread(target=self.reconnect_daemon, daemon=True).start()
            if not startup:
                self.logger.info("断网自动重连已开启。")
        elif not enabled:
            self.reconnect_thread_running = False
            if not startup:
                self.logger.info("断网自动重连已关闭。")

    def reconnect_daemon(self):
        while self.reconnect_thread_running:
            time.sleep(15)
            if not self.reconnect_thread_running or self.is_logging_in:
                continue
            if is_online(self.config.get("check_url")):
                continue

            self.logger.warning("检测到网络断开，准备自动重连。")
            self.set_status("断网重连中", COLORS["warning"], "#fff2dc")
            self.is_logging_in = True
            try:
                self.config = load_config()
                self.config["headless"] = True
                success = do_login_playwright(self.config, self.logger)
                if success:
                    self.set_status("后台守护中", COLORS["success"], "#ebf7f0")
                    self.logger.info("自动重连成功。")
                else:
                    self.set_status("守护等待重试", COLORS["warning"], "#fff2dc")
                    self.logger.warning("自动重连失败，等待下一轮检查。")
            finally:
                self.is_logging_in = False

    def setup_tray(self):
        import pystray

        menu = pystray.Menu(
            pystray.MenuItem("打开窗口", self.show_from_tray, default=True),
            pystray.MenuItem("立即登录", self._tray_login),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("退出程序", self.quit_app),
        )
        self.tray_icon = pystray.Icon(
            "CampusAutoLogin",
            create_tray_image(),
            "校园网自动登录",
            menu,
        )
        self.tray_icon.run()

    def hide_to_tray(self):
        self.root.withdraw()

    def show_from_tray(self, icon=None, item=None):
        self.root.after(0, self._show_window)

    def _show_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _tray_login(self, icon=None, item=None):
        self.root.after(0, self.manual_login)

    def quit_app(self, icon=None, item=None):
        self.reconnect_thread_running = False
        if self.tray_icon:
            self.tray_icon.stop()
        self.root.after(0, self.root.destroy)

    def _silent_startup(self):
        self.hide_to_tray()
        self.logger.info("静默启动完成，开始后台守护。")
        self.manual_login()
        if not self.auto_reconnect_var.get():
            self.auto_reconnect_var.set(True)
            self.toggle_auto_reconnect()


if __name__ == "__main__":
    start_hidden = "--silent" in sys.argv
    root = tk.Tk()
    app = AutoLoginApp(root, start_hidden=start_hidden)
    if not start_hidden:
        root.eval("tk::PlaceWindow . center")
    root.mainloop()

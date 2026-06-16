import json
import logging
import os
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
from functools import lru_cache
from typing import Optional
from urllib.parse import parse_qs, urlparse

import requests

SCRIPT_DIR = (
    os.path.dirname(sys.executable)
    if getattr(sys, "frozen", False)
    else os.path.dirname(os.path.abspath(__file__))
)

APP_DATA_NAME = "SWUST移动校园网登录"

_data_dir_cache: Optional[str] = None


def get_data_dir() -> str:
    """获取数据目录（配置、日志、浏览器数据等）。

    优先级:
    1. --data-dir 命令行参数
    2. exe 同目录存在 config.json（便携模式）
    3. %LOCALAPPDATA%/SWUST移动校园网登录（默认）
    """
    global _data_dir_cache
    if _data_dir_cache is not None:
        return _data_dir_cache

    # 1. 命令行参数 --data-dir
    for i, arg in enumerate(sys.argv):
        if arg == "--data-dir" and i + 1 < len(sys.argv):
            _data_dir_cache = os.path.abspath(sys.argv[i + 1])
            os.makedirs(_data_dir_cache, exist_ok=True)
            return _data_dir_cache

    # 2. 便携模式: exe 同目录有 config.json
    portable_config = os.path.join(SCRIPT_DIR, "config.json")
    if os.path.exists(portable_config):
        _data_dir_cache = SCRIPT_DIR
        return _data_dir_cache

    # 3. 默认数据目录
    if sys.platform == "win32":
        base_dir = os.environ.get("LOCALAPPDATA", SCRIPT_DIR)
    elif sys.platform == "darwin":
        base_dir = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    else:
        base_dir = os.environ.get(
            "XDG_DATA_HOME",
            os.path.join(os.path.expanduser("~"), ".local", "share"),
        )
    _data_dir_cache = os.path.join(base_dir, APP_DATA_NAME)
    os.makedirs(_data_dir_cache, exist_ok=True)
    return _data_dir_cache


def set_data_dir(path: str) -> None:
    """手动设置数据目录（用于 GUI 更改目录时）。"""
    global _data_dir_cache
    _data_dir_cache = os.path.abspath(path)
    os.makedirs(_data_dir_cache, exist_ok=True)

DEFAULT_BROWSER_CHANNEL = "msedge" if sys.platform == "win32" else ""

DEFAULT_CONFIG = {
    "portal_url": "http://218.200.239.185:8888/portalserver/scunioncmccgxsd29.jsp?wlanuserip=&wlanacname=",
    "username": "",
    "password": "",
    "wlanuserip": "",
    "max_retries": 5,
    "retry_delay": 2,
    "check_url": "http://www.baidu.com",
    "log_file": "auto_login.log",
    "headless": True,
    "auto_reconnect": False,
    "browser_channel": DEFAULT_BROWSER_CHANNEL,
    "interface_hint": "",
    "ignore_virtual_adapters": True,
    "preferred_wlanuserip_prefixes": ["1", "2"],
    "strict_preferred_wlanuserip": False,
    "forbidden_wlanuserip_prefixes": ["192.168.", "169.254."],
}

SUCCESS_KEYWORDS = ("认证成功", "登录成功", "success", "online", "welcome", "注销")
RETRYABLE_ERRORS = ("验证码", "认证失败", "error", "timeout", "失败")
FATAL_ERRORS = (
    "账号或密码错误",
    "密码错误",
    "其他终端",
    "存在记录",
    "在线数限制",
    "达到上限",
    "最大连接",
    "重复",
    "欠费",
    "停机",
    "不允许",
)

VIRTUAL_ADAPTER_KEYWORDS = (
    "vpn",
    "virtual",
    "vethernet",
    "hyper-v",
    "vmware",
    "virtualbox",
    "vbox",
    "wsl",
    "wireguard",
    "loopback",
    "tap",
    "tun",
)


def load_config() -> dict:
    config_path = os.path.join(get_data_dir(), "config.json")
    template_path = os.path.join(get_data_dir(), "config.template.json")
    # 也检查 exe 同目录的模板（从打包目录复制）
    script_template = os.path.join(SCRIPT_DIR, "config.template.json")
    if not os.path.exists(template_path) and os.path.exists(script_template):
        shutil.copy2(script_template, template_path)

    if not os.path.exists(config_path) and os.path.exists(template_path):
        shutil.copy2(template_path, config_path)

    if not os.path.exists(config_path):
        return DEFAULT_CONFIG.copy()

    with open(config_path, "r", encoding="utf-8") as file:
        loaded = json.load(file)

    merged = DEFAULT_CONFIG.copy()
    merged.update(loaded)
    if not merged.get("wlanuserip"):
        merged["wlanuserip"] = extract_wlanuserip_from_url(merged.get("portal_url", ""))
    return merged


def save_config(config: dict) -> None:
    config_path = os.path.join(get_data_dir(), "config.json")
    with open(config_path, "w", encoding="utf-8") as file:
        json.dump(config, file, indent=4, ensure_ascii=False)


def setup_logging(log_filename: str) -> logging.Logger:
    logger = logging.getLogger("AutoLogin")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    logger.propagate = False

    formatter = logging.Formatter(
        "[%(asctime)s] %(levelname)-7s %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    log_path = os.path.join(get_data_dir(), log_filename)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)
    return logger


def is_online(check_url: Optional[str] = None) -> bool:
    urls = [check_url or DEFAULT_CONFIG["check_url"], "http://connect.rom.miui.com/generate_204"]
    for url in urls:
        try:
            response = requests.get(url, timeout=2, allow_redirects=False)
            if response.status_code in (200, 204):
                return True
        except requests.RequestException:
            continue
    return False


def extract_wlanuserip_from_url(url: str) -> str:
    if not url:
        return ""
    try:
        parsed = parse_qs(urlparse(url).query)
        return parsed.get("wlanuserip", [""])[0].strip()
    except Exception:
        return ""


def _is_private_ipv4(value: str) -> bool:
    if not value or "." not in value:
        return False
    parts = value.split(".")
    if len(parts) != 4:
        return False
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return False
    if any(n < 0 or n > 255 for n in nums):
        return False
    if nums[0] == 10:
        return True
    if nums[0] == 172 and 16 <= nums[1] <= 31:
        return True
    if nums[0] == 192 and nums[1] == 168:
        return True
    if nums[0] == 100 and 64 <= nums[1] <= 127:
        return True
    return False


def _is_valid_ipv4(value: str) -> bool:
    if not value or "." not in value:
        return False
    parts = value.split(".")
    if len(parts) != 4:
        return False
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return False
    return all(0 <= n <= 255 for n in nums)


def _is_cgnat_ipv4(value: str) -> bool:
    parts = value.split(".")
    if len(parts) != 4:
        return False
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return False
    return nums[0] == 100 and 64 <= nums[1] <= 127


def _is_preferred_wlanuserip(ip: str, config: dict) -> bool:
    if not _is_valid_ipv4(ip):
        return False
    prefixes = config.get("preferred_wlanuserip_prefixes", [])
    if not prefixes:
        return True
    return any(ip.startswith(str(prefix)) for prefix in prefixes)


def _is_forbidden_wlanuserip(ip: str, config: dict) -> bool:
    if not _is_valid_ipv4(ip):
        return True
    forbidden_prefixes = config.get("forbidden_wlanuserip_prefixes", [])
    if not forbidden_prefixes:
        return False
    return any(ip.startswith(str(prefix)) for prefix in forbidden_prefixes)


def _is_virtual_adapter_name(name: str) -> bool:
    lowered = name.lower()
    return any(token in lowered for token in VIRTUAL_ADAPTER_KEYWORDS)


def _read_ipconfig_text() -> str:
    for encoding in ("utf-8", "gbk", "cp936"):
        try:
            result = subprocess.run(
                ["ipconfig"],
                capture_output=True,
                text=True,
                encoding=encoding,
                errors="ignore",
                check=False,
            )
            if result.stdout:
                return result.stdout
        except OSError:
            return ""
    return ""


def _collect_linux_ip_candidates():
    candidates = []
    ipv4_pattern = re.compile(r"(?<!\d)(\d{1,3}(?:\.\d{1,3}){3})(?!\d)")

    try:
        result = subprocess.run(
            ["ip", "-o", "-4", "addr", "show", "scope", "global"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            check=False,
        )
    except OSError:
        result = None

    if result and result.stdout:
        for line in result.stdout.splitlines():
            parts = line.split()
            adapter_name = parts[1] if len(parts) > 1 else "unknown"
            for ip in ipv4_pattern.findall(line):
                if _is_private_ipv4(ip) and not ip.startswith("169.254."):
                    candidates.append((adapter_name, ip))

    if not candidates:
        try:
            result = subprocess.run(
                ["hostname", "-I"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="ignore",
                check=False,
            )
        except OSError:
            result = None

        if result and result.stdout:
            for ip in ipv4_pattern.findall(result.stdout):
                if _is_private_ipv4(ip) and not ip.startswith("169.254."):
                    candidates.append(("hostname", ip))

    seen = set()
    deduped = []
    for adapter_name, ip in candidates:
        key = (adapter_name, ip)
        if key in seen:
            continue
        seen.add(key)
        deduped.append((adapter_name, ip))
    return deduped


def _collect_ipconfig_candidates():
    if platform.system().lower() != "windows":
        return _collect_linux_ip_candidates()

    text = _read_ipconfig_text()
    if not text:
        return []

    candidates = []
    current_adapter = ""
    ipv4_pattern = re.compile(r"(?<!\d)(\d{1,3}(?:\.\d{1,3}){3})(?!\d)")

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped:
            continue

        if not raw_line.startswith(" ") and stripped.endswith(":"):
            current_adapter = stripped[:-1]
            continue

        for ip in ipv4_pattern.findall(stripped):
            if not _is_private_ipv4(ip) or ip.startswith("169.254."):
                continue
            candidates.append((current_adapter or "unknown", ip))

    seen = set()
    deduped = []
    for adapter_name, ip in candidates:
        key = (adapter_name, ip)
        if key in seen:
            continue
        seen.add(key)
        deduped.append((adapter_name, ip))
    return deduped


def _pick_adapter_ip(candidates, config: dict, logger: logging.Logger) -> str:
    if not candidates:
        return ""

    hint = str(config.get("interface_hint", "")).strip().lower()
    if hint:
        hinted = [(name, ip) for name, ip in candidates if hint in name.lower()]
        if hinted:
            hinted_cgnat = [(name, ip) for name, ip in hinted if _is_cgnat_ipv4(ip)]
            picked_name, picked_ip = hinted_cgnat[0] if hinted_cgnat else hinted[0]
            logger.info("根据网卡关键字匹配到: %s -> %s", picked_name, picked_ip)
            return picked_ip
        logger.warning("网卡关键字未匹配到适配器: %s，继续自动选择。", hint)

    ignore_virtual = bool(config.get("ignore_virtual_adapters", True))
    filtered = candidates
    if ignore_virtual:
        non_virtual = [(name, ip) for name, ip in candidates if not _is_virtual_adapter_name(name)]
        if non_virtual:
            filtered = non_virtual

    preferred = [(name, ip) for name, ip in filtered if _is_preferred_wlanuserip(ip, config)]
    if preferred:
        preferred_cgnat = [(name, ip) for name, ip in preferred if _is_cgnat_ipv4(ip)]
        picked_name, picked_ip = preferred_cgnat[0] if preferred_cgnat else preferred[0]
        logger.info("按前缀策略选择网卡地址: %s -> %s", picked_name, picked_ip)
        return picked_ip

    cgnat_first = [(name, ip) for name, ip in filtered if _is_cgnat_ipv4(ip)]
    picked_name, picked_ip = cgnat_first[0] if cgnat_first else filtered[0]
    logger.info("自动选择网卡地址: %s -> %s", picked_name, picked_ip)
    return picked_ip


def _pick_adapter_ip_v2(candidates, config: dict, logger: logging.Logger) -> str:
    if not candidates:
        return ""

    hint = str(config.get("interface_hint", "")).strip().lower()
    if hint:
        hinted = [(name, ip) for name, ip in candidates if hint in name.lower()]
        hinted = [(name, ip) for name, ip in hinted if not _is_forbidden_wlanuserip(ip, config)]
        if hinted:
            hinted_cgnat = [(name, ip) for name, ip in hinted if _is_cgnat_ipv4(ip)]
            picked_name, picked_ip = hinted_cgnat[0] if hinted_cgnat else hinted[0]
            logger.info("Adapter by hint: %s -> %s", picked_name, picked_ip)
            return picked_ip

    ignore_virtual = bool(config.get("ignore_virtual_adapters", True))
    filtered = candidates
    if ignore_virtual:
        non_virtual = [(name, ip) for name, ip in candidates if not _is_virtual_adapter_name(name)]
        if non_virtual:
            filtered = non_virtual

    filtered = [(name, ip) for name, ip in filtered if not _is_forbidden_wlanuserip(ip, config)]
    if not filtered:
        return ""

    preferred = [(name, ip) for name, ip in filtered if _is_preferred_wlanuserip(ip, config)]
    if preferred:
        preferred_cgnat = [(name, ip) for name, ip in preferred if _is_cgnat_ipv4(ip)]
        picked_name, picked_ip = preferred_cgnat[0] if preferred_cgnat else preferred[0]
        logger.info("Adapter by prefix policy: %s -> %s", picked_name, picked_ip)
        return picked_ip

    if config.get("preferred_wlanuserip_prefixes"):
        logger.warning("No adapter IP matched preferred_wlanuserip_prefixes; skip private fallback.")
        return ""

    cgnat_first = [(name, ip) for name, ip in filtered if _is_cgnat_ipv4(ip)]
    picked_name, picked_ip = cgnat_first[0] if cgnat_first else filtered[0]
    logger.info("Adapter fallback selected: %s -> %s", picked_name, picked_ip)
    return picked_ip


def _guess_local_gateway_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("218.200.239.185", 8888))
            local_ip = sock.getsockname()[0]
        if _is_private_ipv4(local_ip):
            return local_ip
    except OSError:
        return ""
    return ""


def _extract_wlanuserip_from_redirect_probe(url: str, timeout: float = 2.0) -> str:
    try:
        response = requests.get(url, timeout=timeout, allow_redirects=False)
    except requests.RequestException:
        return ""

    location = response.headers.get("Location", "")
    wlanuserip = extract_wlanuserip_from_url(location)
    if wlanuserip:
        return wlanuserip

    text = response.text or ""
    marker = "wlanuserip="
    if marker in text:
        tail = text.split(marker, 1)[1]
        candidate = tail.split("&", 1)[0].split('"', 1)[0].split("'", 1)[0].strip()
        if _is_valid_ipv4(candidate):
            return candidate
    return ""


def extract_wlanuserip(config: dict, logger: logging.Logger) -> str:
    local_candidates = _collect_ipconfig_candidates()
    local_ips = {ip for _, ip in local_candidates}
    strict_prefix = bool(config.get("strict_preferred_wlanuserip", True))

    config_wlan_ip = config.get("wlanuserip", "").strip()
    if _is_valid_ipv4(config_wlan_ip) and not _is_forbidden_wlanuserip(config_wlan_ip, config):
        if strict_prefix and not _is_preferred_wlanuserip(config_wlan_ip, config):
            logger.warning(
                "配置中的 wlanuserip=%s 不符合前缀策略，已跳过。",
                config_wlan_ip,
            )
        elif not strict_prefix and not _is_preferred_wlanuserip(config_wlan_ip, config):
            logger.warning(
                "配置中的 wlanuserip=%s 不符合优先前缀，但仍可作为兜底。",
                config_wlan_ip,
            )
        if local_ips and config_wlan_ip not in local_ips:
            logger.warning(
                "配置中的 wlanuserip=%s 不在当前活动网卡地址中，可能是旧 WiFi/有线残留，已跳过。",
                config_wlan_ip,
            )
        elif (not strict_prefix) or _is_preferred_wlanuserip(config_wlan_ip, config):
            logger.info("使用配置中的 wlanuserip: %s", config_wlan_ip)
            return config_wlan_ip

    portal_url = config.get("portal_url", "")
    portal_wlan_ip = extract_wlanuserip_from_url(portal_url)
    if _is_valid_ipv4(portal_wlan_ip) and not _is_forbidden_wlanuserip(portal_wlan_ip, config):
        if strict_prefix and not _is_preferred_wlanuserip(portal_wlan_ip, config):
            logger.warning("portal_url 中 wlanuserip=%s 不符合前缀策略，已跳过。", portal_wlan_ip)
        elif not strict_prefix and not _is_preferred_wlanuserip(portal_wlan_ip, config):
            logger.warning("portal_url 中 wlanuserip=%s 不符合优先前缀，但仍可兜底。", portal_wlan_ip)
        if local_ips and portal_wlan_ip not in local_ips:
            logger.warning(
                "portal_url 中 wlanuserip=%s 不在当前活动网卡地址中，已跳过。",
                portal_wlan_ip,
            )
        elif (not strict_prefix) or _is_preferred_wlanuserip(portal_wlan_ip, config):
            logger.info("从 portal_url 提取 wlanuserip: %s", portal_wlan_ip)
            return portal_wlan_ip

    probe_urls = (
        "http://1.1.1.1",
        "http://neverssl.com",
        "http://www.msftconnecttest.com/connecttest.txt",
        "http://www.baidu.com",
    )
    logger.info("尝试通过网关重定向自动提取 wlanuserip ...")
    for probe_url in probe_urls:
        wlanuserip = _extract_wlanuserip_from_redirect_probe(probe_url)
        if _is_valid_ipv4(wlanuserip) and not _is_forbidden_wlanuserip(wlanuserip, config) and (
            _is_preferred_wlanuserip(wlanuserip, config) or not strict_prefix
        ):
            logger.info("从重定向探测提取 wlanuserip: %s (via %s)", wlanuserip, probe_url)
            return wlanuserip

    picked_ip = _pick_adapter_ip_v2(local_candidates, config, logger)
    if picked_ip:
        logger.warning("重定向探测失败，回退到网卡选择结果: %s", picked_ip)
        return picked_ip

    guessed = _guess_local_gateway_ip()
    if guessed:
        logger.warning("重定向与网卡匹配失败，回退使用路由出口地址: %s", guessed)
        return guessed

    logger.warning("自动提取 wlanuserip 失败，未发现可用内网地址。")
    return ""


def build_login_url(wlanuserip: str) -> str:
    return (
        "http://218.200.239.185:8888/portalserver/user/unionautologin.do"
        "?brasip=221.182.124.1"
        "&braslogoutip="
        "&area=union"
        f"&wlanuserip={wlanuserip}"
        "&redirectUrl=example/sccmcceducookie/cnunion"
        "&domain=@cmccgxsd"
        "&wlanparameter=null"
    )


def analyze_page_result(page_text: str) -> str:
    normalized = page_text.lower()
    for keyword in FATAL_ERRORS:
        if keyword.lower() in normalized:
            return "fatal"
    for keyword in RETRYABLE_ERRORS:
        if keyword.lower() in normalized:
            return "retry"
    for keyword in SUCCESS_KEYWORDS:
        if keyword.lower() in normalized:
            return "success"
    return "unknown"


@lru_cache(maxsize=1)
def get_ocr():
    from ddddocr import DdddOcr

    return DdddOcr(show_ad=False, beta=True)


def recognize_captcha(image_bytes: bytes, logger: Optional[logging.Logger] = None) -> str:
    try:
        result = get_ocr().classification(image_bytes).strip()
        if not result and logger:
            logger.warning("OCR 未识别出验证码内容。")
        return result
    except Exception as exc:
        if logger:
            logger.error("OCR 识别异常: %s", exc)
        return ""


def _launch_browser(playwright_api, config: dict, user_data_dir: str):
    launch_options = {
        "user_data_dir": user_data_dir,
        "headless": bool(config.get("headless", True)),
        "viewport": {"width": 1440, "height": 960},
        "ignore_https_errors": True,
        "user_agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/122.0.0.0 Safari/537.36"
        ),
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--ignore-certificate-errors",
        ],
    }

    channel = config.get("browser_channel", "msedge").strip()
    if channel:
        launch_options["channel"] = channel

    try:
        return playwright_api.chromium.launch_persistent_context(**launch_options)
    except Exception:
        launch_options.pop("channel", None)
        return playwright_api.chromium.launch_persistent_context(**launch_options)


def do_login_playwright(config: dict, logger: logging.Logger) -> bool:
    from playwright.sync_api import sync_playwright

    username = config.get("username", "").strip()
    password = config.get("password", "").strip()
    if not username or not password:
        logger.error("缺少用户名或密码，无法继续登录。")
        return False

    wlanuserip = extract_wlanuserip(config, logger)
    if not wlanuserip:
        logger.error("无法获取 wlanuserip，请确认当前已连接到需要认证的网络。")
        return False

    if config.get("wlanuserip") != wlanuserip:
        config["wlanuserip"] = wlanuserip
        try:
            save_config(config)
        except Exception:
            pass

    login_url = build_login_url(wlanuserip)
    logger.info("打开认证页面: %s", login_url)

    user_data_dir = os.path.join(get_data_dir(), "chrome_profile")
    os.makedirs(user_data_dir, exist_ok=True)

    with sync_playwright() as playwright_api:
        context = _launch_browser(playwright_api, config, user_data_dir)
        page = context.pages[0] if context.pages else context.new_page()
        page.set_default_timeout(15000)

        try:
            page.goto(login_url, wait_until="domcontentloaded")
            page.wait_for_load_state("networkidle")

            page.locator("#username").fill(username)
            page.locator("#pwd").fill(password)
            logger.info("已填写账号信息。")

            captcha = page.locator("#randomimage")
            if captcha.count() and captcha.first.is_visible():
                captcha_bytes = captcha.first.screenshot()
                captcha_text = recognize_captcha(captcha_bytes, logger)
                if not captcha_text:
                    return False
                page.locator("#ps").fill(captcha_text)
                logger.info("已完成验证码识别。")
            else:
                logger.info("当前页面未显示验证码。")

            login_button = page.locator("#login_btn")
            if login_button.count() and login_button.first.is_visible():
                login_button.first.click()
            else:
                page.evaluate("checkform(document.getElementById('login_btn'))")

            page.wait_for_timeout(3000)
            page_text = page.content()
            result = analyze_page_result(page_text)

            if result == "fatal":
                logger.error("认证被系统拒绝，请检查账号状态或设备占用情况。")
                return False
            if result == "retry":
                logger.warning("认证未通过，本次结果可重试。")
                return False
            if result == "success":
                logger.info("页面返回登录成功。")
                return True

            logger.info("页面未给出明确结果，转为在线状态校验。")
            if is_online(config.get("check_url")):
                logger.info("网络已连通，判定为登录成功。")
                return True

            logger.warning("网络仍未连通，登录失败。")
            return False
        except Exception as exc:
            logger.error("登录流程异常: %s", exc)
            try:
                screenshot_path = os.path.join(get_data_dir(), "debug_screenshot_playwright.png")
                page.screenshot(path=screenshot_path)
                logger.info("已保存故障截图: %s", screenshot_path)
            except Exception:
                pass
            return False
        finally:
            context.close()


def run_login_attempts(config: dict, logger: logging.Logger, force_login: bool = False) -> bool:
    if not force_login and is_online(config.get("check_url")):
        logger.info("当前网络已连通，无需重复登录。")
        return True

    max_retries = max(1, int(config.get("max_retries", 5)))
    retry_delay = max(1, int(config.get("retry_delay", 2)))

    for attempt in range(1, max_retries + 1):
        logger.info("开始第 %s/%s 次登录尝试。", attempt, max_retries)
        if do_login_playwright(config, logger):
            return True
        if attempt < max_retries:
            logger.info("等待 %s 秒后重试。", retry_delay)
            time.sleep(retry_delay)

    logger.error("连续 %s 次尝试后仍未成功。", max_retries)
    return False


def main() -> None:
    config = load_config()
    logger = setup_logging(config.get("log_file", DEFAULT_CONFIG["log_file"]))
    force_login = "--force" in sys.argv

    logger.info("=" * 50)
    logger.info("校园网自动登录脚本启动")
    logger.info("=" * 50)

    run_login_attempts(config, logger, force_login=force_login)


if __name__ == "__main__":
    main()

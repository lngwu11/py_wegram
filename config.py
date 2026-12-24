import os
import sys
from typing import Callable, Dict, List, Optional

import requests
from loguru import logger
from pydantic import BaseModel, Field
from requests import RequestException

from utils.locales import Locale
import time
import threading


class Service(BaseModel):
    port: int
    wxid: str
    baseurl: str
    device_id: str = ""


class CaiChengYu(BaseModel):
    enable: bool
    saveimg_wxids: List[str]
    img_time_range: List[str]
    text_time_range: List[str]
    weekdays: List[int]


class QiangHongBao(BaseModel):
    blacklist: List[str]


class AdminAuth(BaseModel):
    username: str = ""
    password: str = ""
    token: str = ""


class MediaLimit(BaseModel):
    max_video_bytes: int = 20 * 1024 * 1024


class Config(BaseModel):
    logfile: str
    loglevel: str
    ntfy_url: str

    service: Service
    ccy: CaiChengYu
    qhb: QiangHongBao = Field(default_factory=lambda: QiangHongBao(blacklist=[]))
    admin: AdminAuth = Field(default_factory=AdminAuth)
    media: MediaLimit = Field(default_factory=MediaLimit)


def app_dir() -> str:
    """可写目录：源码运行时是项目根，PyInstaller 打包后是 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def resource_dir(*parts: str) -> str:
    """只读资源目录。打包后静态页在 _MEIPASS 里。"""
    base = getattr(sys, "_MEIPASS", app_dir())
    return os.path.join(base, *parts)


# 启动时进程环境快照：系统环境变量优先于 .env，且不被后续写回覆盖。
_PROCESS_ENV = dict(os.environ)


def _cli_env_file(argv: Optional[List[str]] = None) -> str:
    """从命令行解析 --env-file。"""
    args = list(sys.argv[1:] if argv is None else argv)
    for i, arg in enumerate(args):
        if arg == "--env-file" and i + 1 < len(args):
            return args[i + 1].strip()
        if arg.startswith("--env-file="):
            return arg.split("=", 1)[1].strip()
    return ""


def resolve_env_file(explicit: str = "") -> str:
    """
    配置文件路径优先级：
    1. 显式传入 / --env-file
    2. 环境变量 ENV_FILE
    3. 默认 <app_dir>/.env
    """
    explicit = (explicit or "").strip()
    if explicit:
        return os.path.abspath(explicit)
    cli = _cli_env_file().strip()
    if cli:
        return os.path.abspath(cli)
    env = (_PROCESS_ENV.get("ENV_FILE") or os.environ.get("ENV_FILE") or "").strip()
    if env:
        return os.path.abspath(env)
    return os.path.join(app_dir(), ".env")


ROOT = app_dir()
CONFIG_PATH = resolve_env_file()
ENV_PATH = CONFIG_PATH
# 未指定 DATA_DIR 时保持旧布局：库在 data/，日志和媒体在项目根。
# 指定 DATA_DIR 后，数据库、日志、媒体、头像都写到该目录。
DATA_DIR = os.path.join(ROOT, "data")
RUNTIME_ROOT = ROOT
INSTANCE_DIR = ""
WEB_DIR = resource_dir("web")
WEB_LEGACY_DIR = resource_dir("web_legacy")

_ENV_ORDER = [
    "LOG_FILE",
    "LOG_LEVEL",
    "NTFY_URL",
    "HTTP_PORT",
    "WXID",
    "BASE_URL",
    "DEVICE_ID",
    "MAX_VIDEO_BYTES",
    "CCY_ENABLE",
    "CCY_SAVEIMG_WXIDS",
    "CCY_IMG_TIME_RANGE",
    "CCY_TEXT_TIME_RANGE",
    "CCY_WEEKDAYS",
    "QHB_BLACKLIST",
    "ADMIN_USERNAME",
    "ADMIN_PASSWORD",
    "ADMIN_TOKEN",
]


def _split_csv(value: str) -> List[str]:
    return [part.strip() for part in (value or "").split(",") if part.strip()]


def _parse_bool(value: str, fallback: bool) -> bool:
    text = (value or "").strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return fallback


def parse_env_file(path: str) -> Dict[str, str]:
    """解析 .env，规则对齐 wechat881：忽略空行/注释，不覆盖已有系统环境变量。"""
    values: Dict[str, str] = {}
    if not path or not os.path.isfile(path):
        return values
    with open(path, "r", encoding="utf-8") as f:
        first = True
        for raw in f:
            line = raw.rstrip("\r\n")
            if first:
                line = line.lstrip("\ufeff")
                first = False
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].strip()
            if "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
                val = val[1:-1]
            elif " #" in val:
                val = val.split(" #", 1)[0].strip()
            if key:
                values[key] = val
    return values


def _env_get(key: str, file_values: Dict[str, str], fallback: str = "") -> str:
    process_val = (_PROCESS_ENV.get(key) or "").strip()
    if process_val:
        return process_val
    file_val = (file_values.get(key) or "").strip()
    if file_val:
        return file_val
    return fallback


def _config_from_values(file_values: Dict[str, str]) -> Config:
    weekdays_raw = _split_csv(_env_get("CCY_WEEKDAYS", file_values, "0,2,3,6"))
    weekdays: List[int] = []
    for item in weekdays_raw:
        try:
            weekdays.append(int(item))
        except ValueError:
            continue
    return Config(
        logfile=_env_get("LOG_FILE", file_values, "./logs/wegram.log"),
        loglevel=_env_get("LOG_LEVEL", file_values, "info"),
        ntfy_url=_env_get("NTFY_URL", file_values, ""),
        service=Service(
            port=int(_env_get("HTTP_PORT", file_values, "8089") or "8089"),
            wxid=_env_get("WXID", file_values, ""),
            baseurl=_env_get("BASE_URL", file_values, "http://127.0.0.1:8062/api"),
            device_id=_env_get("DEVICE_ID", file_values, ""),
        ),
        ccy=CaiChengYu(
            enable=_parse_bool(_env_get("CCY_ENABLE", file_values, "false"), False),
            saveimg_wxids=_split_csv(_env_get("CCY_SAVEIMG_WXIDS", file_values, "")),
            img_time_range=_split_csv(_env_get("CCY_IMG_TIME_RANGE", file_values, "17:59:55,18:00:30"))
            or ["17:59:55", "18:00:30"],
            text_time_range=_split_csv(_env_get("CCY_TEXT_TIME_RANGE", file_values, "18:00:00,18:01:30"))
            or ["18:00:00", "18:01:30"],
            weekdays=weekdays or [0, 2, 3, 6],
        ),
        qhb=QiangHongBao(blacklist=_split_csv(_env_get("QHB_BLACKLIST", file_values, ""))),
        admin=AdminAuth(
            username=_env_get("ADMIN_USERNAME", file_values, ""),
            password=_env_get("ADMIN_PASSWORD", file_values, ""),
            token=_env_get("ADMIN_TOKEN", file_values, ""),
        ),
        media=MediaLimit(
            max_video_bytes=int(_env_get("MAX_VIDEO_BYTES", file_values, str(20 * 1024 * 1024)) or str(20 * 1024 * 1024))
        ),
    )


def load_config(file_path: str) -> Config:
    return _config_from_values(parse_env_file(file_path))


def _abs_path(path: str) -> str:
    text = (path or "").strip()
    if not text:
        return ""
    if os.path.isabs(text):
        return os.path.abspath(text)
    return os.path.abspath(os.path.join(ROOT, text))


def bind_runtime_dirs(file_values: Optional[Dict[str, str]] = None) -> None:
    """按当前 .env 绑定运行目录。须在导入数据库/媒体模块之前调用。"""
    global DATA_DIR, RUNTIME_ROOT, INSTANCE_DIR
    values = file_values if file_values is not None else parse_env_file(CONFIG_PATH)
    raw = _env_get("DATA_DIR", values, "")
    if raw:
        INSTANCE_DIR = _abs_path(raw)
        os.makedirs(INSTANCE_DIR, exist_ok=True)
        DATA_DIR = INSTANCE_DIR
        RUNTIME_ROOT = INSTANCE_DIR
        return
    INSTANCE_DIR = ""
    DATA_DIR = os.path.join(ROOT, "data")
    RUNTIME_ROOT = ROOT


def runtime_path(*parts: str) -> str:
    return os.path.join(RUNTIME_ROOT, *parts)


def media_relpath(path: str) -> str:
    return os.path.relpath(path, RUNTIME_ROOT).replace("\\", "/")


def resolve_media_path(rel: str) -> str:
    text = (rel or "").replace("\\", "/").lstrip("/")
    if not text:
        return ""
    return os.path.join(RUNTIME_ROOT, text.replace("/", os.sep))


def resolve_logfile(logfile: Optional[str] = None) -> str:
    text = (logfile if logfile is not None else cfg.logfile) or "./logs/wegram.log"
    text = text.strip() or "./logs/wegram.log"
    if os.path.isabs(text):
        return os.path.abspath(text)
    base = INSTANCE_DIR or ROOT
    if text.startswith("./") or text.startswith(".\\"):
        text = text[2:]
    return os.path.abspath(os.path.join(base, text))


def log_dir() -> str:
    path = os.path.dirname(resolve_logfile())
    return path or runtime_path("logs")


def _raw_from_config(current: Config) -> dict:
    return {
        "logfile": current.logfile,
        "loglevel": current.loglevel,
        "ntfy_url": current.ntfy_url,
        "service": current.service.model_dump(),
        "ccy": current.ccy.model_dump(),
        "qhb": current.qhb.model_dump(),
        "admin": current.admin.model_dump(),
        "media": current.media.model_dump(),
    }


def load_raw_config() -> dict:
    """返回与旧 yaml 结构兼容的字典，供管理页和登录流程写回。"""
    return _raw_from_config(load_config(CONFIG_PATH))


def _quote_env(value: str) -> str:
    text = "" if value is None else str(value)
    if text == "" or any(ch in text for ch in ' \t#"\'') or text.startswith("#"):
        escaped = text.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    return text


def _env_map_from_raw(raw: dict) -> Dict[str, str]:
    service = raw.get("service") or {}
    ccy = raw.get("ccy") or {}
    qhb = raw.get("qhb") or {}
    admin = raw.get("admin") or {}
    media = raw.get("media") or {}
    weekdays = ccy.get("weekdays") or []
    return {
        "LOG_FILE": str(raw.get("logfile") or "./logs/wegram.log"),
        "LOG_LEVEL": str(raw.get("loglevel") or "info"),
        "NTFY_URL": str(raw.get("ntfy_url") or ""),
        "HTTP_PORT": str(service.get("port") or 8089),
        "WXID": str(service.get("wxid") or ""),
        "BASE_URL": str(service.get("baseurl") or "http://127.0.0.1:8062/api"),
        "DEVICE_ID": str(service.get("device_id") or ""),
        "MAX_VIDEO_BYTES": str(media.get("max_video_bytes") or 20 * 1024 * 1024),
        "CCY_ENABLE": "true" if ccy.get("enable") else "false",
        "CCY_SAVEIMG_WXIDS": ",".join(ccy.get("saveimg_wxids") or []),
        "CCY_IMG_TIME_RANGE": ",".join(ccy.get("img_time_range") or []),
        "CCY_TEXT_TIME_RANGE": ",".join(ccy.get("text_time_range") or []),
        "CCY_WEEKDAYS": ",".join(str(x) for x in weekdays),
        "QHB_BLACKLIST": ",".join(qhb.get("blacklist") or []),
        "ADMIN_USERNAME": str(admin.get("username") or ""),
        "ADMIN_PASSWORD": str(admin.get("password") or ""),
        "ADMIN_TOKEN": str(admin.get("token") or ""),
    }


def _write_env_file(path: str, values: Dict[str, str]) -> None:
    lines: List[str] = []
    seen = set()
    if os.path.isfile(path):
        with open(path, "r", encoding="utf-8") as f:
            for raw_line in f:
                stripped = raw_line.strip()
                body = stripped[7:].strip() if stripped.startswith("export ") else stripped
                if body and not body.startswith("#") and "=" in body:
                    key = body.split("=", 1)[0].strip()
                    if key in values:
                        lines.append(f"{key}={_quote_env(values[key])}\n")
                        seen.add(key)
                        continue
                lines.append(raw_line if raw_line.endswith("\n") else raw_line + "\n")
    if not lines:
        lines.append("# Wegram 运行配置，复制自 .env.example\n")
    for key in _ENV_ORDER:
        if key not in seen and key in values:
            lines.append(f"{key}={_quote_env(values[key])}\n")
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def save_raw_config(raw: dict) -> Config:
    """校验后写回当前 .env，并刷新内存配置。"""
    values = _env_map_from_raw(raw)
    checked = _config_from_values(values)
    _write_env_file(CONFIG_PATH, values)
    reload_config()
    return checked


def set_env_file(path: str) -> None:
    """运行时切换 .env 路径（启动早期调用）。"""
    global CONFIG_PATH, ENV_PATH, cfg, PORT, WXID, BASE_URL, watcher
    CONFIG_PATH = resolve_env_file(path)
    ENV_PATH = CONFIG_PATH
    values = parse_env_file(CONFIG_PATH)
    cfg = _config_from_values(values)
    bind_runtime_dirs(values)
    PORT = cfg.service.port
    WXID = cfg.service.wxid
    BASE_URL = cfg.service.baseurl
    init_logger(cfg.logfile, cfg.loglevel.upper(), cfg.ntfy_url)
    if watcher is not None:
        watcher.stop()
    watcher = ConfigWatcher(CONFIG_PATH, reload_callback=reload_config)
    watcher.start()
    logger.info(f"Using env file: {CONFIG_PATH}")
    logger.info(
        "Config: port={} wxid={} baseurl={} device_id_set={} data_dir={}",
        cfg.service.port,
        cfg.service.wxid,
        cfg.service.baseurl,
        bool(cfg.service.device_id),
        DATA_DIR,
    )


# 兼容旧调用名
set_config_path = set_env_file


cfg = load_config(CONFIG_PATH)
bind_runtime_dirs()


def reload_config():
    global cfg, PORT, WXID, BASE_URL
    cfg = load_config(CONFIG_PATH)
    PORT = cfg.service.port
    WXID = cfg.service.wxid
    BASE_URL = cfg.service.baseurl
    logger.info(
        "Reload config: port={} wxid={} baseurl={}",
        cfg.service.port,
        cfg.service.wxid,
        cfg.service.baseurl,
    )


class ConfigWatcher:
    def __init__(self, config_path: str, reload_callback: Callable, interval: float = 3.0):
        self.config_path = os.path.abspath(config_path)
        self.reload_callback = reload_callback
        self.interval = interval
        self.last_mtime = self._get_mtime()
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)

    def _get_mtime(self) -> float:
        try:
            return os.path.getmtime(self.config_path)
        except OSError:
            return 0.0

    def _watch(self):
        while not self._stop_event.is_set():
            try:
                current_mtime = self._get_mtime()
                if current_mtime != self.last_mtime:
                    logger.info(f"[ConfigWatcher] 检测到配置文件修改: {self.config_path}")
                    self.last_mtime = current_mtime
                    self.reload_callback()
            except Exception as e:
                logger.error(f"[ConfigWatcher] 错误: {e}")
            time.sleep(self.interval)

    def start(self):
        if self._thread.is_alive():
            return
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self._thread.start()
        logger.info(f"[ConfigWatcher] 开始监听配置文件: {self.config_path}")

    def stop(self):
        self._stop_event.set()
        if self._thread.is_alive():
            self._thread.join(timeout=2)
        logger.info("[ConfigWatcher] 已停止监听")


class Notifier:
    LEVEL = "NOTIFY"

    def __init__(self, url=""):
        self.url = url
        try:
            logger.level(Notifier.LEVEL, no=35, color="<magenta><bold>")
        except (TypeError, ValueError):
            pass

    def write(self, message):
        level = message.record["level"].name
        if not self.url or level != "NOTIFY":
            return

        time_str = message.record["time"].strftime("%Y-%m-%d %H:%M:%S")
        msg = message.record["message"]
        content = f"{time_str} | {level}\n{msg}"

        try:
            if "qyapi.weixin.qq.com" in self.url:
                requests.post(
                    self.url,
                    json={"msgtype": "text", "text": {"content": content}},
                    timeout=10,
                )
            else:
                requests.post(self.url, data=content.encode(encoding="utf-8"), timeout=10)
        except RequestException as e:
            err = e if e.response is None else e.response.content.decode()
            logger.error(f"Failed to post log to: {self.url}, err: {err}")


def init_logger(logfile=None, level=None, ntfy_url=None):
    logfile = resolve_logfile(logfile if logfile is not None else cfg.logfile)
    level = level if level is not None else cfg.loglevel.upper()
    ntfy_url = ntfy_url if ntfy_url is not None else cfg.ntfy_url
    path, filename = os.path.split(logfile)
    name, suffix = os.path.splitext(filename)
    if path:
        os.makedirs(path, exist_ok=True)
    log_file_path = f"{path}/{name}.{{time:YYYY-MM-DD}}{suffix}" if path else f"{name}.{{time:YYYY-MM-DD}}{suffix}"

    logger.remove()
    logger.add(sys.stdout, level=level, enqueue=True)
    logger.add(log_file_path, level=level, enqueue=True, rotation="00:00", retention="30 days", encoding="utf8")
    logger.add(Notifier(ntfy_url), enqueue=True)


init_logger()
logger.info(f"Using env file: {CONFIG_PATH}")
logger.info(
    "Config: port={} wxid={} baseurl={} device_id_set={} data_dir={}",
    cfg.service.port,
    cfg.service.wxid,
    cfg.service.baseurl,
    bool(cfg.service.device_id),
    DATA_DIR,
)

watcher = ConfigWatcher(CONFIG_PATH, reload_callback=reload_config)
watcher.start()

PORT = cfg.service.port
WXID = cfg.service.wxid
BASE_URL = cfg.service.baseurl

LOCALE = Locale("zh")

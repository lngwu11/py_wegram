"""单进程多账号：按微信号分目录，并承接旧数据迁移。"""

from __future__ import annotations

import contextvars
import os
import re
import shutil
import sqlite3
import threading
import time
from collections import Counter
from typing import Dict, List, Optional

from loguru import logger

import config

_WXID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_PENDING_RE = re.compile(r"^_pending(?:_[0-9]+)?$")
_REMOVED_MARK = ".removed"
_current: contextvars.ContextVar[str] = contextvars.ContextVar("wegram_account", default="")
_lock = threading.RLock()
_accounts: Dict[str, "AccountRuntime"] = {}
_order: List[str] = []
_ready = False
_default_id = ""

_MEDIA_NAMES = (
    "avatars",
    "chat_images",
    "chat_videos",
    "chat_emojis",
    "chat_files",
    "contact.json",
    "contact.json.imported",
    "group.json",
    "group.json.imported",
)


def _blank_login_state() -> dict:
    return {
        "phase": "idle",
        "step": "idle",
        "message": "",
        "uuid": "",
        "qrBase64": "",
        "needCode": False,
        "ticket": "",
        "officialUrl": "",
        "scanStatus": None,
        "updatedAt": 0,
    }


def _blank_guard() -> dict:
    return {
        "recovering": False,
        "last_trigger_ts": 0.0,
        "expect_heartbeat": False,
        "idle_notified": False,
        "lock": None,
    }


def _blank_sync() -> dict:
    return {
        "busy": False,
        "last": {"ts": 0, "contacts": "", "groups": "", "reason": "", "message": ""},
    }


class AccountRuntime:
    def __init__(self, spec: dict):
        self.id = spec["id"]
        self.wxid = spec.get("wxid") or ""
        self.baseurl = spec.get("baseurl") or "http://127.0.0.1:8062/api"
        self.device_id = spec.get("device_id") or ""
        self.ntfy_url = spec.get("ntfy_url") or ""
        raw_limit = spec.get("max_video_bytes")
        self.max_video_bytes = config.DEFAULT_MAX_VIDEO_BYTES if raw_limit in (None, "") else max(0, int(raw_limit))
        self.receive_messages = True
        self.data_dir = spec["data_dir"]
        self.runtime_root = spec["runtime_root"]
        self.instance_dir = spec.get("instance_dir") or spec["runtime_root"]
        self.legacy = False
        self.implicit = False
        self.db_conn = None
        self.db_lock = threading.Lock()
        self.store = None
        self.contacts = None
        self.groups = None
        self.plugins: dict = {}
        self.login_state = _blank_login_state()
        self.login_status = None
        self.last_heartbeat = ""
        self.guard = _blank_guard()
        self.sync = _blank_sync()
        self.ccy_md5s: dict = {}
        self.ccy_save_file = ""

    def public(self) -> dict:
        return {
            "id": self.id,
            "wxid": self.wxid,
            "baseurl": self.baseurl,
            "deviceId": self.device_id,
            "ntfyUrl": self.ntfy_url,
            "maxVideoBytes": self.max_video_bytes,
            "receiveMessages": bool(self.receive_messages),
            "login": self.login_status,
            "pending": not bool(self.wxid),
        }


def accounts_root() -> str:
    return os.path.join(config.ROOT, "accounts")


def account_root(account_id: str) -> str:
    return os.path.join(accounts_root(), account_id)


def _dirs_for(account_id: str) -> dict:
    root = account_root(account_id)
    data_dir = os.path.join(root, "data")
    os.makedirs(data_dir, exist_ok=True)
    return {
        "data_dir": data_dir,
        "runtime_root": root,
        "instance_dir": root,
    }


def _values() -> dict:
    return config.parse_env_file(config.CONFIG_PATH)


def _get(key: str, values: dict, fallback: str = "") -> str:
    return config.env_get(key, values, fallback)


def _env_suffix(wxid: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "_", wxid).upper()


def _safe_wxid(wxid: str) -> str:
    text = (wxid or "").strip()
    if not text or not _WXID_RE.match(text) or text.startswith("_"):
        return ""
    return text


def infer_wxid_from_db(db_path: str) -> str:
    """从已有聊天记录识别本机微信号。已登录账号启动后不会再走登录流程。"""
    if not db_path or not os.path.isfile(db_path):
        return ""
    try:
        con = sqlite3.connect(db_path)
        rows = con.execute("SELECT from_wxid, to_wxid FROM messages").fetchall()
        con.close()
    except Exception:
        return ""
    if not rows:
        return ""

    group_to = Counter()
    peers: Dict[str, set] = {}
    appear = Counter()
    for frm, to in rows:
        frm = str(frm or "").strip()
        to = str(to or "").strip()
        if frm.endswith("@chatroom"):
            safe_to = _safe_wxid(to)
            if safe_to:
                group_to[safe_to] += 1
        for item in (frm, to):
            safe = _safe_wxid(item)
            if safe:
                appear[safe] += 1
        left = frm[:-9] if frm.endswith("@chatroom") else frm
        right = to[:-9] if to.endswith("@chatroom") else to
        left_id = frm if frm.endswith("@chatroom") else _safe_wxid(frm)
        right_id = to if to.endswith("@chatroom") else _safe_wxid(to)
        if left_id and right_id and left_id != right_id:
            if _safe_wxid(frm):
                peers.setdefault(frm, set()).add(to or right)
            if _safe_wxid(to):
                peers.setdefault(to, set()).add(frm or left)

    if group_to:
        wxid, count = group_to.most_common(1)[0]
        if count >= max(1, int(sum(group_to.values()) * 0.8)):
            return wxid

    ranked = sorted(
        ((len(peers.get(wxid) or ()), appear[wxid], wxid) for wxid in appear),
        reverse=True,
    )
    if not ranked:
        return ""
    if len(ranked) == 1 or ranked[0][0] > ranked[1][0]:
        return ranked[0][2]
    return ""


def _has_db(root: str) -> bool:
    return os.path.isfile(os.path.join(root, "data", "wegram.db"))


def _dir_empty(path: str) -> bool:
    if not os.path.isdir(path):
        return True
    try:
        return not os.listdir(path)
    except OSError:
        return False


def _move_path(src: str, dest: str) -> None:
    if not os.path.exists(src):
        return
    if os.path.abspath(src) == os.path.abspath(dest):
        return
    if os.path.exists(dest):
        if os.path.isdir(dest) and _dir_empty(dest):
            os.rmdir(dest)
        else:
            logger.warning(f"迁移跳过，目标已存在: {dest}")
            return
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.move(src, dest)


def _move_log_files(src_dir: str, dest_dir: str) -> None:
    if not src_dir or not dest_dir:
        return
    if os.path.abspath(src_dir) == os.path.abspath(dest_dir):
        return
    if not os.path.isdir(src_dir):
        return
    os.makedirs(dest_dir, exist_ok=True)
    for name in os.listdir(src_dir):
        src = os.path.join(src_dir, name)
        dest = os.path.join(dest_dir, name)
        if not os.path.isfile(src) or os.path.exists(dest):
            continue
        try:
            shutil.move(src, dest)
        except OSError:
            try:
                shutil.copy2(src, dest)
            except OSError as exc:
                logger.warning(f"迁移日志失败 {src}: {exc}")
    try:
        if os.path.isdir(src_dir) and not os.listdir(src_dir):
            os.rmdir(src_dir)
    except OSError:
        pass


def migrate_account_logs(account_id: str, runtime_root: str = "") -> None:
    """把账号目录里的旧日志迁到 LOG_FILE 所在目录/<账号>/。"""
    dest = config.account_log_dir(account_id)
    if runtime_root:
        _move_log_files(os.path.join(runtime_root, "logs"), dest)


def relocate_account_logs(old_id: str, new_id: str) -> None:
    if not old_id or not new_id or old_id == new_id:
        return
    config.close_account_logs(old_id)
    _move_log_files(config.account_log_dir(old_id), config.account_log_dir(new_id))


def _copy_logs(src_root: str, dest_root: str, account_id: str = "") -> None:
    """旧实例日志迁到配置日志目录下的账号子目录。进程日志目录本身不搬。"""
    dest_logs = config.account_log_dir(account_id) if account_id else os.path.join(dest_root, "logs")
    src_logs = os.path.join(src_root, "logs")
    process_logs = os.path.abspath(config.log_root())
    if os.path.isdir(src_logs) and os.path.abspath(src_logs) != process_logs:
        _move_log_files(src_logs, dest_logs)
    if os.path.isdir(src_root) and os.path.abspath(src_root) != os.path.abspath(config.ROOT):
        os.makedirs(dest_logs, exist_ok=True)
        for name in os.listdir(src_root):
            if name.startswith("wegram") and name.endswith(".log"):
                src = os.path.join(src_root, name)
                dest = os.path.join(dest_logs, name)
                if os.path.isfile(src) and not os.path.exists(dest):
                    try:
                        shutil.move(src, dest)
                    except OSError as exc:
                        logger.warning(f"迁移日志失败 {src}: {exc}")


def _move_legacy_tree(src_root: str, dest_root: str, legacy_db_dir: str) -> None:
    os.makedirs(dest_root, exist_ok=True)
    dest_data = os.path.join(dest_root, "data")
    if os.path.isdir(dest_data) and _dir_empty(dest_data):
        os.rmdir(dest_data)
    _move_path(legacy_db_dir, dest_data)
    for name in _MEDIA_NAMES:
        _move_path(os.path.join(src_root, name), os.path.join(dest_root, name))
    _copy_logs(src_root, dest_root, os.path.basename(dest_root))


def _legacy_sources(values: dict) -> List[tuple]:
    """返回仍留在旧位置的数据：(来源根目录, 数据库目录, 对应微信号)。"""
    found = []
    raw_data_dir = _get("DATA_DIR", values, "")
    if raw_data_dir:
        root = config.abs_path(raw_data_dir)
        db_dir = os.path.join(root, "data")
        if os.path.isfile(os.path.join(db_dir, "wegram.db")) or os.path.isdir(os.path.join(root, "chat_images")):
            found.append((root, db_dir, _get("WXID", values, "")))
    legacy_db = os.path.join(config.ROOT, "data")
    if os.path.isfile(os.path.join(legacy_db, "wegram.db")):
        found.append((config.ROOT, legacy_db, _get("WXID", values, "")))
    return found


def _slot_for_legacy(values: dict, wxid: str) -> str:
    safe = _safe_wxid(wxid)
    if safe:
        return safe
    return "_pending"


def migrate_legacy(values: Optional[dict] = None) -> None:
    """把旧目录和按账号标识保存的目录迁到 accounts/<wxid>/。"""
    values = values if values is not None else _values()
    os.makedirs(accounts_root(), exist_ok=True)

    for src_root, db_dir, wxid in _legacy_sources(values):
        wxid = _safe_wxid(wxid) or infer_wxid_from_db(os.path.join(db_dir, "wegram.db"))
        slot = _slot_for_legacy(values, wxid)
        dest = account_root(slot)
        if os.path.abspath(src_root) == os.path.abspath(dest):
            continue
        if _has_db(dest):
            logger.info(f"旧数据目标已存在，保留现有目录: {dest}")
            continue
        had_db = os.path.isfile(os.path.join(db_dir, "wegram.db"))
        logger.info(f"迁移旧账号数据 {src_root} -> {dest}")
        _move_legacy_tree(src_root, dest, db_dir)
        if had_db and (os.path.isfile(os.path.join(db_dir, "wegram.db")) or not _has_db(dest)):
            raise RuntimeError(f"旧数据迁移未完成: {db_dir} -> {dest}")

    # 上一版按账号标识保存：accounts/shop 或 DATA_DIR/shop
    old_ids = config.split_csv(_get("ACCOUNTS", values, ""))
    for index, old_id in enumerate(old_ids):
        prefix = "ACCOUNT_" + old_id.upper() + "_"
        wxid = _safe_wxid(_get(prefix + "WXID", values, _get("WXID", values, "") if index == 0 else ""))
        if old_id == wxid and _has_db(account_root(old_id)):
            continue
        candidates = [account_root(old_id)]
        raw_data_dir = _get("DATA_DIR", values, "")
        if raw_data_dir:
            candidates.append(os.path.join(config.abs_path(raw_data_dir), old_id))
        src = next((path for path in candidates if os.path.isdir(path) and (_has_db(path) or os.path.isdir(os.path.join(path, "data")))), "")
        if not src:
            continue
        wxid = wxid or infer_wxid_from_db(os.path.join(src, "data", "wegram.db"))
        slot = wxid or (old_id if _PENDING_RE.match(old_id) else f"_pending_{index + 1}")
        dest = account_root(slot)
        if os.path.abspath(src) == os.path.abspath(dest) or _has_db(dest):
            continue
        logger.info(f"迁移账号目录 {src} -> {dest}")
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(src, dest)


def _account_meta(account_id: str, values: dict, primary: bool) -> dict:
    wxid = account_id if _safe_wxid(account_id) else ""
    suffix = _env_suffix(wxid) if wxid else ""
    base = _get("BASE_URL", values, "http://127.0.0.1:8062/api") or "http://127.0.0.1:8062/api"
    device = _get("DEVICE_ID", values, "") if primary else ""
    if suffix:
        base = _get(f"WXID_{suffix}_BASE_URL", values, base) or base
        device = _get(f"WXID_{suffix}_DEVICE_ID", values, device)
    if not wxid:
        base = _get(f"PENDING_{account_id.upper()}_BASE_URL", values, base) or base
    ntfy = _get("NTFY_URL", values, "") if primary else ""
    if suffix:
        ntfy = _get(f"WXID_{suffix}_NTFY_URL", values, ntfy)
    if not wxid:
        ntfy = _get(f"PENDING_{account_id.upper()}_NTFY_URL", values, ntfy)
    return {"wxid": wxid, "baseurl": base, "device_id": device, "ntfy_url": ntfy}


def _removed_mark_path(account_id: str) -> str:
    return os.path.join(account_root(account_id), _REMOVED_MARK)


def _is_removed(account_id: str) -> bool:
    return bool(account_id) and os.path.isfile(_removed_mark_path(account_id))


def _mark_removed(account_id: str) -> None:
    os.makedirs(account_root(account_id), exist_ok=True)
    with open(_removed_mark_path(account_id), "w", encoding="utf-8") as file:
        file.write(str(int(time.time())))


def _clear_removed(account_id: str) -> None:
    path = _removed_mark_path(account_id)
    if os.path.isfile(path):
        os.remove(path)


def parse_specs(values: Optional[dict] = None) -> List[dict]:
    values = values if values is not None else _values()
    ids: List[str] = []

    def add(account_id: str) -> None:
        if account_id and account_id not in ids and not _is_removed(account_id):
            ids.append(account_id)

    primary = _safe_wxid(_get("WXID", values, ""))
    if primary:
        add(primary)
    for item in config.split_csv(_get("WXIDS", values, "")):
        safe = _safe_wxid(item)
        if safe:
            add(safe)
    for item in config.split_csv(_get("PENDING_ACCOUNTS", values, "")):
        if _PENDING_RE.match(item):
            add(item)
    if os.path.isdir(accounts_root()):
        for name in sorted(os.listdir(accounts_root())):
            if name.startswith("."):
                continue
            if (_safe_wxid(name) or _PENDING_RE.match(name)) and os.path.isdir(account_root(name)):
                add(name)
    if not ids:
        add(primary or "_pending")

    specs = []
    for index, account_id in enumerate(ids):
        meta = _account_meta(account_id, values, primary=(index == 0 or account_id == primary))
        specs.append({"id": account_id, **meta, **_dirs_for(account_id)})
    return specs


def _close_objects(acc: AccountRuntime) -> None:
    if acc.store is not None:
        try:
            acc.store.close()
        except Exception:
            pass
        acc.store = None
    if acc.db_conn is not None:
        try:
            acc.db_conn.close()
        except Exception:
            pass
        acc.db_conn = None
    acc.contacts = None
    acc.groups = None
    acc.plugins = {}


def _open_objects(acc: AccountRuntime) -> None:
    if acc.store is not None:
        return
    token = bind(acc.id)
    try:
        from admin.store import MessageStore
        from utils.contact_manager import ContactManager
        from utils.group_manager import GroupMemberManager
        from plugins import registry

        os.makedirs(acc.data_dir, exist_ok=True)
        os.makedirs(acc.runtime_root, exist_ok=True)
        acc.store = MessageStore(os.path.join(acc.data_dir, "wegram.db"))
        acc.contacts = ContactManager()
        acc.groups = GroupMemberManager()
        registry.load()
        _load_account_settings(acc)
    finally:
        reset(token)


def _seed_settings(acc: AccountRuntime) -> dict:
    values = _values()
    seeded = {
        "wxid": acc.wxid or "",
        "baseurl": acc.baseurl or _get("BASE_URL", values, "http://127.0.0.1:8062/api"),
        "device_id": acc.device_id or "",
        "ntfy_url": acc.ntfy_url or "",
        "max_video_bytes": str(_legacy_max_video_bytes()),
        "receive_messages": "1",
    }
    if not seeded["device_id"] and acc.wxid and acc.wxid == _safe_wxid(_get("WXID", values, "")):
        seeded["device_id"] = _get("DEVICE_ID", values, "")
    if not seeded["ntfy_url"] and _account_has_history(acc):
        seeded["ntfy_url"] = _get("NTFY_URL", values, "")
    return seeded


def _account_has_history(acc: AccountRuntime) -> bool:
    if acc.store is None:
        return False
    try:
        with acc.store.lock:
            row = acc.store.conn.execute("SELECT 1 FROM messages LIMIT 1").fetchone()
        return bool(row)
    except Exception:
        return False


def _legacy_max_video_bytes() -> int:
    values = _values()
    raw = _get("MAX_VIDEO_BYTES", values, "")
    if not raw:
        return config.DEFAULT_MAX_VIDEO_BYTES
    try:
        return max(0, int(raw))
    except ValueError:
        return config.DEFAULT_MAX_VIDEO_BYTES


def _parse_max_video_bytes(value) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return config.DEFAULT_MAX_VIDEO_BYTES


def _parse_bool(value, fallback: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value or "").strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return fallback


def _load_account_settings(acc: AccountRuntime) -> None:
    from admin import db

    stored = db.load_settings()
    if not stored:
        stored = _seed_settings(acc)
        db.save_settings(stored)
    acc.wxid = _safe_wxid(stored.get("wxid") or "") or acc.wxid
    acc.baseurl = (stored.get("baseurl") or acc.baseurl or "").strip() or acc.baseurl
    acc.device_id = (stored.get("device_id") or acc.device_id or "").strip()
    acc.ntfy_url = (stored.get("ntfy_url") or "").strip()
    missing = {}
    if acc.wxid and not stored.get("wxid"):
        missing["wxid"] = acc.wxid
    if "max_video_bytes" not in stored:
        acc.max_video_bytes = _legacy_max_video_bytes()
        missing["max_video_bytes"] = str(acc.max_video_bytes)
    else:
        acc.max_video_bytes = _parse_max_video_bytes(stored.get("max_video_bytes"))
    if "receive_messages" not in stored:
        acc.receive_messages = True
        missing["receive_messages"] = "1"
    else:
        acc.receive_messages = _parse_bool(stored.get("receive_messages"), True)
    if missing:
        db.save_settings(missing)


def persist_account_settings(
    *,
    baseurl: Optional[str] = None,
    device_id: Optional[str] = None,
    ntfy_url: Optional[str] = None,
    max_video_bytes=None,
    receive_messages=None,
) -> dict:
    acc = current()
    updates = {}
    if baseurl is not None:
        acc.baseurl = (baseurl or "").strip() or acc.baseurl
        updates["baseurl"] = acc.baseurl
    if device_id is not None:
        acc.device_id = (device_id or "").strip()
        updates["device_id"] = acc.device_id
    if ntfy_url is not None:
        acc.ntfy_url = (ntfy_url or "").strip()
        updates["ntfy_url"] = acc.ntfy_url
    if max_video_bytes is not None:
        acc.max_video_bytes = _parse_max_video_bytes(max_video_bytes)
        updates["max_video_bytes"] = str(acc.max_video_bytes)
    if receive_messages is not None:
        acc.receive_messages = _parse_bool(receive_messages, True)
        updates["receive_messages"] = "1" if acc.receive_messages else "0"
    if acc.wxid:
        updates["wxid"] = acc.wxid
    from admin import db
    db.save_settings(updates)
    return acc.public()


def _persist_registry() -> None:
    """账号清单以 accounts/ 目录和各账号库为准，不再写回配置文件。"""
    return


def ensure_ready() -> None:
    global _ready, _default_id
    if _ready:
        return
    with _lock:
        if _ready:
            return
        migrate_legacy()
        specs = parse_specs()
        _accounts.clear()
        _order.clear()
        for spec in specs:
            acc = AccountRuntime(spec)
            _accounts[acc.id] = acc
            _order.append(acc.id)
        _default_id = _order[0]
        _ready = True
    for account_id in list(_order):
        acc = _accounts[account_id]
        migrate_account_logs(acc.wxid or acc.id, acc.runtime_root)
        _open_objects(acc)
    recover_wxids_from_history()
    logger.info(
        "账号已加载: {}",
        ", ".join(f"{item.wxid or item.id}@{item.runtime_root}" for item in all_accounts()),
    )


def reload_specs() -> None:
    if not _ready:
        return
    specs = {item["id"]: item for item in parse_specs()}
    created = []
    with _lock:
        for account_id, spec in specs.items():
            acc = _accounts.get(account_id)
            if acc is None:
                acc = AccountRuntime(spec)
                _accounts[account_id] = acc
                _order.append(account_id)
                created.append(acc)
                continue
            acc.wxid = spec.get("wxid") or acc.wxid
    for acc in created:
        migrate_account_logs(acc.wxid or acc.id, acc.runtime_root)
        _open_objects(acc)
        logger.info(f"新增账号已加载 id={acc.id} root={acc.runtime_root}")


def all_accounts() -> List[AccountRuntime]:
    ensure_ready()
    return [_accounts[account_id] for account_id in _order if account_id in _accounts]


def multi() -> bool:
    ensure_ready()
    return len(_order) > 1


def default_id() -> str:
    ensure_ready()
    return _default_id


def current_id() -> str:
    ensure_ready()
    account_id = _current.get() or _default_id
    if account_id not in _accounts:
        return _default_id
    return account_id


def current() -> AccountRuntime:
    ensure_ready()
    return _accounts[current_id()]


def receive_messages_enabled() -> bool:
    """当前账号是否收录消息。关闭后仍接收回调，只跑已开启的插件。"""
    acc = current_optional()
    if acc is None:
        return True
    return bool(getattr(acc, "receive_messages", True))


def current_optional() -> Optional[AccountRuntime]:
    if not _ready:
        return None
    account_id = _current.get() or _default_id
    return _accounts.get(account_id) or _accounts.get(_default_id)


def bound_optional() -> Optional[AccountRuntime]:
    """仅返回当前上下文明确绑定的账号，未绑定时不回落到默认账号。"""
    if not _ready:
        return None
    account_id = _current.get()
    if not account_id:
        return None
    return _accounts.get(account_id)


def get(account_id: str) -> Optional[AccountRuntime]:
    ensure_ready()
    return _accounts.get(account_id)


def bind(account_id: str):
    ensure_ready()
    if account_id not in _accounts:
        account_id = _default_id
    return _current.set(account_id)


def reset(token) -> None:
    _current.reset(token)


def resolve_request_id(request) -> str:
    ensure_ready()
    raw = (
        (request.headers.get("X-Wegram-Account") or "")
        or (request.query.get("account") or "")
        or (request.cookies.get("wegram_account") or "")
    ).strip()
    if raw and raw in _accounts:
        return raw
    if raw:
        for acc in _accounts.values():
            if acc.wxid and acc.wxid == raw:
                return acc.id
    return _default_id


def _payload_wxid(payload) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in ("Wxid", "wxid", "WxId", "UserName"):
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    data = payload.get("Data")
    if isinstance(data, dict):
        for key in ("Wxid", "wxid", "WxId"):
            value = data.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def resolve_callback(path_wxid: str = "", payload=None) -> str:
    """按回调路径或报文里的微信号找到账号。"""
    ensure_ready()
    wanted = _safe_wxid(path_wxid) or _safe_wxid(_payload_wxid(payload))
    if wanted:
        for acc in all_accounts():
            if acc.wxid == wanted or acc.id == wanted:
                return acc.id
        pending = [
            acc for acc in all_accounts()
            if not acc.wxid and (acc.login_state.get("phase") or "") in (
                "scan", "need_code", "opening_heartbeat", "qr"
            )
        ]
        if len(pending) == 1:
            return pending[0].id
        if len(_order) == 1:
            account_id = _default_id
            acc = _accounts.get(account_id)
            if acc is not None and not acc.wxid:
                token = bind(account_id)
                try:
                    persist_wxid(wanted)
                finally:
                    reset(token)
                return wanted if wanted in _accounts else current_id()
            return account_id
        return ""
    if len(_order) == 1:
        return _default_id
    return ""


def remember_wxid(wxid: str) -> None:
    wxid = _safe_wxid(wxid)
    if wxid:
        current().wxid = wxid


def remember_device_id(device_id: str) -> None:
    device_id = (device_id or "").strip()
    if device_id:
        current().device_id = device_id


def _adopt_wxid(acc: AccountRuntime, wxid: str) -> None:
    """登录得到微信号后，把临时目录归到 accounts/<wxid>/。"""
    global _default_id
    wxid = _safe_wxid(wxid)
    if not wxid:
        raise ValueError("微信号无效，无法按微信号保存数据")
    if acc.id == wxid and acc.wxid == wxid:
        return
    dest = account_root(wxid)
    src = acc.runtime_root
    _close_objects(acc)
    if os.path.abspath(src) != os.path.abspath(dest):
        os.makedirs(accounts_root(), exist_ok=True)
        if _has_db(dest):
            # 这个微信号以前登录过，继续用原来的目录和配置
            _clear_removed(wxid)
            if os.path.isdir(src) and _PENDING_RE.match(acc.id):
                shutil.rmtree(src, ignore_errors=True)
        else:
            if os.path.isdir(dest) and not _has_db(dest):
                shutil.rmtree(dest, ignore_errors=True)
            if os.path.isdir(src):
                shutil.move(src, dest)
            else:
                os.makedirs(os.path.join(dest, "data"), exist_ok=True)
    old_id = acc.id
    acc.id = wxid
    acc.wxid = wxid
    dirs = _dirs_for(wxid)
    acc.data_dir = dirs["data_dir"]
    acc.runtime_root = dirs["runtime_root"]
    acc.instance_dir = dirs["instance_dir"]
    relocate_account_logs(old_id, wxid)
    migrate_account_logs(wxid, acc.runtime_root)
    with _lock:
        _accounts.pop(old_id, None)
        _accounts[wxid] = acc
        _order[:] = [wxid if item == old_id else item for item in _order]
        if _default_id == old_id:
            _default_id = wxid
    _open_objects(acc)
    _current.set(wxid)


def recover_wxids_from_history() -> None:
    """配置没有微信号、账号也已登录时，用本地记录把临时目录归位。"""
    for acc in list(all_accounts()):
        if acc.wxid:
            continue
        wxid = infer_wxid_from_db(os.path.join(acc.data_dir, "wegram.db"))
        if not wxid:
            continue
        token = bind(acc.id)
        try:
            logger.info(f"从本地记录识别微信号 {wxid}，目录归位到 accounts/{wxid}/")
            persist_wxid(wxid)
        finally:
            reset(token)


def persist_wxid(wxid: str) -> None:
    wxid = _safe_wxid(wxid)
    if not wxid:
        return
    acc = current()
    _adopt_wxid(acc, wxid)
    persist_account_settings()


def persist_device_id(device_id: str) -> None:
    persist_account_settings(device_id=device_id)


def _next_pending_id() -> str:
    if "_pending" not in _accounts and not os.path.isdir(account_root("_pending")):
        return "_pending"
    index = 2
    while True:
        candidate = f"_pending_{index}"
        if candidate not in _accounts and not os.path.isdir(account_root(candidate)):
            return candidate
        index += 1


def add_account(baseurl: str = "") -> dict:
    ensure_ready()
    account_id = _next_pending_id()
    values = _values()
    base = (baseurl or "").strip() or _get("BASE_URL", values, "http://127.0.0.1:8062/api")
    spec = {
        "id": account_id,
        "wxid": "",
        "baseurl": base,
        "device_id": "",
        "ntfy_url": "",
        **_dirs_for(account_id),
    }
    acc = AccountRuntime(spec)
    with _lock:
        _accounts[account_id] = acc
        _order.append(account_id)
    migrate_account_logs(acc.id, acc.runtime_root)
    _open_objects(acc)
    token = bind(account_id)
    try:
        persist_account_settings(baseurl=base, ntfy_url="")
    finally:
        reset(token)
    return acc.public()


def _sync_env_account_list() -> None:
    """账号清单以当前启用的登录位置为准，已移除账号不写回 .env。"""
    values = _values()
    remaining = all_accounts()
    remaining_wxids = [acc.wxid for acc in remaining if acc.wxid]
    remaining_pending = [acc.id for acc in remaining if not acc.wxid and _PENDING_RE.match(acc.id)]
    primary = remaining_wxids[0] if remaining_wxids else ""
    updates = {
        "WXID": primary,
        "WXIDS": ",".join(wxid for wxid in remaining_wxids if wxid != primary),
        "PENDING_ACCOUNTS": ",".join(remaining_pending),
    }
    current_map = {
        "WXID": _get("WXID", values, ""),
        "WXIDS": _get("WXIDS", values, ""),
        "PENDING_ACCOUNTS": _get("PENDING_ACCOUNTS", values, ""),
    }
    changed = {key: value for key, value in updates.items() if (current_map.get(key) or "") != value}
    if changed:
        config.update_env_keys(changed)


def list_detached() -> list:
    """已从管理台移除、但本地记录仍保留的登录位置。"""
    ensure_ready()
    found = []
    if not os.path.isdir(accounts_root()):
        return found
    for name in sorted(os.listdir(accounts_root())):
        if name in _accounts or not _is_removed(name):
            continue
        if not (_safe_wxid(name) or _PENDING_RE.match(name)):
            continue
        found.append({
            "id": name,
            "wxid": name if _safe_wxid(name) else "",
            "pending": bool(_PENDING_RE.match(name)),
        })
    return found


def restore_account(account_id: str) -> dict:
    """把已移除的登录位置重新加回管理台，沿用原来的记录和配置。"""
    ensure_ready()
    account_id = (account_id or "").strip()
    if not account_id or not (_safe_wxid(account_id) or _PENDING_RE.match(account_id)):
        raise ValueError("账号不存在")
    if account_id in _accounts:
        _clear_removed(account_id)
        return get(account_id).public()
    if not os.path.isdir(account_root(account_id)):
        raise ValueError("没有可复用的本地记录")
    _clear_removed(account_id)
    spec = {"id": account_id, **_account_meta(account_id, _values(), primary=False), **_dirs_for(account_id)}
    acc = AccountRuntime(spec)
    with _lock:
        _accounts[account_id] = acc
        if account_id not in _order:
            _order.append(account_id)
    migrate_account_logs(acc.wxid or acc.id, acc.runtime_root)
    _open_objects(acc)
    _sync_env_account_list()
    logger.info(f"已恢复账号 {account_id}")
    return acc.public()


def remove_account(account_id: str) -> dict:
    """从管理台移除登录位置，保留本地记录和配置以便下次复用。"""
    global _default_id
    ensure_ready()
    account_id = (account_id or "").strip()
    acc = _accounts.get(account_id)
    if acc is None:
        raise ValueError("账号不存在")

    log_ids = [item for item in (acc.wxid, acc.id) if item]
    for log_id in dict.fromkeys(log_ids):
        config.close_account_logs(log_id)
    _close_objects(acc)
    try:
        _mark_removed(account_id)
    except Exception:
        _open_objects(acc)
        raise

    with _lock:
        _accounts.pop(account_id, None)
        _order[:] = [item for item in _order if item != account_id]
        if _order:
            if _default_id == account_id or _default_id not in _accounts:
                _default_id = _order[0]
        else:
            _default_id = ""

    if not _order:
        add_account()

    if _current.get() == account_id:
        _current.set(_default_id)

    _sync_env_account_list()
    logger.info(f"已移除账号 {account_id}，本地记录已保留")
    return {
        "removed": account_id,
        "current": default_id(),
        "items": [item.public() for item in all_accounts()],
        "detached": list_detached(),
    }

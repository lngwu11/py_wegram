import json
from typing import Optional

import config
from admin.db import connection, lock

_DEFAULT_CCY = {
    "saveimg_wxids": [],
    "img_time_range": ["17:59:55", "18:00:30"],
    "text_time_range": ["18:00:00", "18:01:30"],
    "weekdays": [0, 2, 3, 6],
}
_DEFAULT_QHB = {"blacklist": []}
_LEGACY_PLUGIN_KEYS = (
    "CCY_ENABLE",
    "CCY_SAVEIMG_WXIDS",
    "CCY_IMG_TIME_RANGE",
    "CCY_TEXT_TIME_RANGE",
    "CCY_WEEKDAYS",
    "QHB_BLACKLIST",
)


def _cache() -> dict:
    from admin.accounts import current
    return current().plugins


def _legacy_values() -> dict:
    return config.parse_env_file(config.CONFIG_PATH)


def _legacy_present(values: dict) -> bool:
    for key in _LEGACY_PLUGIN_KEYS:
        if (config._PROCESS_ENV.get(key) or "").strip():
            return True
        if key in values:
            return True
    return False


def _parse_bool(value: str, fallback: bool) -> bool:
    text = (value or "").strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off"):
        return False
    return fallback


def _legacy_ccy(values: dict) -> tuple:
    weekdays = []
    for item in config.split_csv(config.env_get("CCY_WEEKDAYS", values, "0,2,3,6")):
        try:
            weekdays.append(int(item))
        except ValueError:
            continue
    enabled = _parse_bool(config.env_get("CCY_ENABLE", values, "false"), False)
    payload = {
        "saveimg_wxids": config.split_csv(config.env_get("CCY_SAVEIMG_WXIDS", values, "")),
        "img_time_range": config.split_csv(config.env_get("CCY_IMG_TIME_RANGE", values, "17:59:55,18:00:30"))
        or list(_DEFAULT_CCY["img_time_range"]),
        "text_time_range": config.split_csv(config.env_get("CCY_TEXT_TIME_RANGE", values, "18:00:00,18:01:30"))
        or list(_DEFAULT_CCY["text_time_range"]),
        "weekdays": weekdays or list(_DEFAULT_CCY["weekdays"]),
    }
    return enabled, payload


def _seed_plugins() -> None:
    values = _legacy_values()
    if _legacy_present(values):
        ccy_enabled, ccy = _legacy_ccy(values)
        qhb = {"blacklist": config.split_csv(config.env_get("QHB_BLACKLIST", values, ""))}
    else:
        ccy_enabled = False
        ccy = dict(_DEFAULT_CCY)
        qhb = dict(_DEFAULT_QHB)
    rows = [
        ("ccy", "猜成语", int(ccy_enabled), json.dumps(ccy, ensure_ascii=False)),
        ("qhb", "抢红包", 1, json.dumps(qhb, ensure_ascii=False)),
    ]
    with lock():
        conn = connection()
        conn.executemany(
            "INSERT INTO plugins (id, name, enabled, config_json) VALUES (?, ?, ?, ?)",
            rows,
        )
        conn.commit()


def load() -> None:
    cache = _cache()
    with lock():
        rows = connection().execute("SELECT id, name, enabled, config_json FROM plugins").fetchall()
    if not rows:
        _seed_plugins()
        with lock():
            rows = connection().execute("SELECT id, name, enabled, config_json FROM plugins").fetchall()
    cache.clear()
    cache.update({
        row["id"]: {
            "id": row["id"],
            "name": row["name"],
            "enabled": bool(row["enabled"]),
            "config": json.loads(row["config_json"] or "{}"),
        }
        for row in rows
    })


def list_plugins() -> list:
    cache = _cache()
    if not cache:
        load()
        cache = _cache()
    return list(cache.values())


def enabled(plugin_id: str) -> bool:
    cache = _cache()
    if not cache:
        load()
        cache = _cache()
    item = cache.get(plugin_id)
    return bool(item and item["enabled"])


def get_config(plugin_id: str) -> dict:
    cache = _cache()
    if not cache:
        load()
        cache = _cache()
    item = cache.get(plugin_id) or {}
    return dict(item.get("config") or {})


def update(plugin_id: str, enabled_flag: Optional[bool] = None, plugin_config: Optional[dict] = None) -> Optional[dict]:
    cache = _cache()
    if not cache:
        load()
        cache = _cache()
    item = cache.get(plugin_id)
    if not item:
        return None
    if enabled_flag is not None:
        item["enabled"] = bool(enabled_flag)
    if plugin_config is not None:
        item["config"] = plugin_config
    with lock():
        connection().execute(
            "UPDATE plugins SET enabled=?, config_json=? WHERE id=?",
            (int(item["enabled"]), json.dumps(item["config"], ensure_ascii=False), plugin_id),
        )
        connection().commit()
    return item

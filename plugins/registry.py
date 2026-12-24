import json
from typing import Optional

import config
from admin.db import connection, lock


def _cache() -> dict:
    from admin.accounts import current
    return current().plugins


def _seed_from_config() -> None:
    ccy = config.cfg.ccy.model_dump()
    ccy_enabled = bool(ccy.pop("enable", False))
    qhb = config.cfg.qhb.model_dump()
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
        _seed_from_config()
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

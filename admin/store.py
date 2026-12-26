import os
import sqlite3
import threading
from typing import Optional

import config


class MessageStore:
    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute("PRAGMA synchronous=NORMAL")
        self.lock = threading.RLock()
        self._conversations_ready = False
        self._init()

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def _init(self):
        with self.lock:
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    msg_id TEXT PRIMARY KEY,
                    new_msg_id TEXT,
                    msg_type TEXT,
                    from_wxid TEXT,
                    to_wxid TEXT,
                    sender_wxid TEXT,
                    contact_name TEXT,
                    sender_name TEXT,
                    create_time INTEGER,
                    text TEXT,
                    cdn_file TEXT,
                    media_path TEXT,
                    raw_xml TEXT
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_time ON messages(create_time)"
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_from_time ON messages(from_wxid, create_time, msg_id)"
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_to_time ON messages(to_wxid, create_time, msg_id)"
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_messages_sender_time ON messages(sender_wxid, create_time)"
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    peer TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    last_msg_id TEXT NOT NULL DEFAULT '',
                    last_time INTEGER NOT NULL DEFAULT 0,
                    last_text TEXT NOT NULL DEFAULT '',
                    contact_name TEXT NOT NULL DEFAULT '',
                    sender_name TEXT NOT NULL DEFAULT '',
                    total INTEGER NOT NULL DEFAULT 0,
                    unread INTEGER NOT NULL DEFAULT 0
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_conversations_kind_time ON conversations(kind, last_time DESC)"
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hongbao (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    send_id TEXT,
                    chatroom_id TEXT,
                    chatroom_name TEXT,
                    sender_wxid TEXT,
                    sender_name TEXT,
                    amount INTEGER DEFAULT 0,
                    total_amount INTEGER DEFAULT 0,
                    rec_num INTEGER DEFAULT 0,
                    total_num INTEGER DEFAULT 0,
                    message TEXT
                )
                """
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_hongbao_time ON hongbao(created_at)"
            )
            self.conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_hongbao_send ON hongbao(send_id, status)"
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS friend_requests (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at INTEGER NOT NULL,
                    from_wxid TEXT,
                    from_nickname TEXT,
                    content TEXT,
                    v1 TEXT,
                    v2 TEXT,
                    scene INTEGER DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'pending'
                )
                """
            )
            self.conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_friend_req_v1 ON friend_requests(v1)"
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS conversation_reads (
                    peer TEXT PRIMARY KEY,
                    last_read_ts INTEGER NOT NULL DEFAULT 0,
                    last_read_msg_id TEXT NOT NULL DEFAULT ''
                )
                """
            )
            self.conn.commit()
            self._seed_conversation_reads()

    def save(self, row: dict) -> None:
        self._ensure_conversations()
        with self.lock:
            self.conn.execute(
                """
                INSERT INTO messages (
                    msg_id, new_msg_id, msg_type, from_wxid, to_wxid, sender_wxid,
                    contact_name, sender_name, create_time, text, cdn_file, media_path, raw_xml
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(msg_id) DO NOTHING
                """,
                (
                    str(row.get("msg_id") or ""),
                    str(row.get("new_msg_id") or ""),
                    str(row.get("msg_type") or ""),
                    row.get("from_wxid") or "",
                    row.get("to_wxid") or "",
                    row.get("sender_wxid") or "",
                    row.get("contact_name") or "",
                    row.get("sender_name") or "",
                    int(row.get("create_time") or 0),
                    row.get("text") or "",
                    row.get("cdn_file") or "",
                    row.get("media_path") or "",
                    row.get("raw_xml") or "",
                ),
            )
            inserted = self.conn.execute("SELECT changes()").fetchone()[0] > 0
            if inserted:
                self._touch_conversation_locked(row)
            self.conn.commit()

    def update_names(self, msg_id: str, contact_name: str, sender_name: str) -> None:
        with self.lock:
            self.conn.execute(
                "UPDATE messages SET contact_name=?, sender_name=? WHERE msg_id=?",
                (contact_name or "", sender_name or "", str(msg_id)),
            )
            self.conn.execute(
                """
                UPDATE conversations
                SET contact_name=?, sender_name=?
                WHERE last_msg_id=?
                """,
                (contact_name or "", sender_name or "", str(msg_id)),
            )
            self.conn.commit()

    def latest_real_name(self, wxid: str) -> str:
        wxid = (wxid or "").strip()
        if not wxid:
            return ""
        with self.lock:
            row = self.conn.execute(
                """
                SELECT sender_name, contact_name FROM messages
                WHERE sender_wxid=?
                ORDER BY create_time DESC, msg_id DESC
                LIMIT 30
                """,
                (wxid,),
            ).fetchall()
        for item in row:
            for key in ("sender_name", "contact_name"):
                name = (item[key] or "").strip()
                if name and not name.startswith("微信_") and not name.startswith("企微_") and name != wxid:
                    return name
        return ""

    def replace_placeholder_names(self, wxid: str, name: str) -> int:
        wxid = (wxid or "").strip()
        name = (name or "").strip()
        if not wxid or not name:
            return 0
        with self.lock:
            cur = self.conn.execute(
                """
                UPDATE messages
                SET
                    contact_name=CASE
                        WHEN (from_wxid=? OR to_wxid=?)
                             AND (contact_name IS NULL OR contact_name='' OR contact_name LIKE '微信_%' OR contact_name LIKE '企微_%' OR contact_name=?)
                        THEN ? ELSE contact_name END,
                    sender_name=CASE
                        WHEN sender_wxid=?
                             AND (sender_name IS NULL OR sender_name='' OR sender_name LIKE '微信_%' OR sender_name LIKE '企微_%' OR sender_name=?)
                        THEN ? ELSE sender_name END
                WHERE sender_wxid=? OR from_wxid=? OR to_wxid=?
                """,
                (wxid, wxid, wxid, name, wxid, wxid, name, wxid, wxid, wxid),
            )
            self.conn.commit()
            return int(cur.rowcount or 0)

    def update_media(self, msg_id: str, media_path: str) -> None:
        with self.lock:
            self.conn.execute(
                "UPDATE messages SET media_path=? WHERE msg_id=?",
                (media_path, str(msg_id)),
            )
            self.conn.commit()

    def _seed_conversation_reads(self) -> None:
        """首次启用未读：把现有会话水位标到最新，避免历史全变未读。"""
        self_wxid = ""
        try:
            self_wxid = str(config.cfg.service.wxid or "")
        except Exception:
            self_wxid = ""
        with self.lock:
            n = self.conn.execute("SELECT COUNT(*) FROM conversation_reads").fetchone()[0]
            if n:
                return
            has_msg = self.conn.execute("SELECT 1 FROM messages LIMIT 1").fetchone()
            if not has_msg:
                return
            self.conn.execute(
                """
                INSERT OR IGNORE INTO conversation_reads (peer, last_read_ts, last_read_msg_id)
                SELECT peer, MAX(create_time), ''
                FROM (
                    SELECT
                        CASE
                            WHEN from_wxid LIKE '%@chatroom' THEN from_wxid
                            WHEN from_wxid = ? THEN to_wxid
                            ELSE from_wxid
                        END AS peer,
                        create_time
                    FROM messages
                )
                WHERE peer IS NOT NULL AND peer != ''
                GROUP BY peer
                """,
                (self_wxid,),
            )
            self.conn.commit()

    @staticmethod
    def _peer_messages_clause(peer: str) -> tuple:
        """会话消息：群聊包含自己发出的消息（from 自己、to 群）。"""
        if str(peer).endswith("@chatroom"):
            return "(from_wxid = ? OR to_wxid = ?)", [peer, peer]
        return "(from_wxid = ? OR to_wxid = ?) AND from_wxid NOT LIKE '%@chatroom'", [peer, peer]

    def _peer_filter_sql(self, kind: str, col: str = "peer") -> str:
        if kind == "group":
            return f"{col} LIKE '%@chatroom'"
        if kind == "official":
            return f"{col} NOT LIKE '%@chatroom' AND {col} LIKE 'gh\\_%' ESCAPE '\\'"
        if kind == "chat":
            return f"{col} NOT LIKE 'gh\\_%' ESCAPE '\\'"
        return f"{col} NOT LIKE '%@chatroom' AND {col} NOT LIKE 'gh\\_%' ESCAPE '\\'"

    @staticmethod
    def _self_wxid(self_wxid: str = "") -> str:
        text = (self_wxid or "").strip()
        if text:
            return text
        try:
            return str(config.cfg.service.wxid or "")
        except Exception:
            return ""

    @staticmethod
    def _peer_kind(peer: str) -> str:
        if (peer or "").endswith("@chatroom"):
            return "group"
        if (peer or "").startswith("gh_"):
            return "official"
        return "private"

    @classmethod
    def _peer_author(cls, row: dict, self_wxid: str) -> tuple:
        from_wxid = str(row.get("from_wxid") or "")
        to_wxid = str(row.get("to_wxid") or "")
        sender = str(row.get("sender_wxid") or "")
        if from_wxid.endswith("@chatroom"):
            return from_wxid, sender or from_wxid
        if self_wxid and from_wxid == self_wxid:
            return to_wxid, from_wxid
        return from_wxid, sender or from_wxid

    def _ensure_conversations(self, self_wxid: str = "") -> None:
        with self.lock:
            if self._conversations_ready:
                return
            n = self.conn.execute("SELECT COUNT(*) FROM conversations").fetchone()[0]
            if n:
                self._conversations_ready = True
                return
            has_msg = self.conn.execute("SELECT 1 FROM messages LIMIT 1").fetchone()
            if has_msg:
                self._rebuild_conversations_locked(self_wxid)
            self._conversations_ready = True

    def rebuild_conversations(self, self_wxid: str = "") -> None:
        with self.lock:
            self._rebuild_conversations_locked(self_wxid)
            self._conversations_ready = True

    def _rebuild_conversations_locked(self, self_wxid: str = "") -> None:
        self_wxid = self._self_wxid(self_wxid)
        reads = {
            str(row["peer"]): (int(row["last_read_ts"] or 0), str(row["last_read_msg_id"] or ""))
            for row in self.conn.execute(
                "SELECT peer, last_read_ts, last_read_msg_id FROM conversation_reads"
            ).fetchall()
        }
        agg = {}
        for row in self.conn.execute(
            """
            SELECT msg_id, from_wxid, to_wxid, sender_wxid, contact_name, sender_name, create_time, text
            FROM messages
            """
        ):
            item = dict(row)
            peer, author = self._peer_author(item, self_wxid)
            if not peer:
                continue
            current = agg.get(peer)
            ts = int(item.get("create_time") or 0)
            msg_id = str(item.get("msg_id") or "")
            if current is None:
                current = {
                    "peer": peer,
                    "kind": self._peer_kind(peer),
                    "last_msg_id": msg_id,
                    "last_time": ts,
                    "last_text": item.get("text") or "",
                    "contact_name": item.get("contact_name") or "",
                    "sender_name": item.get("sender_name") or "",
                    "total": 0,
                    "unread": 0,
                }
                agg[peer] = current
            current["total"] += 1
            last_ts = int(current["last_time"] or 0)
            if ts > last_ts or (ts == last_ts and msg_id > str(current["last_msg_id"] or "")):
                current["last_msg_id"] = msg_id
                current["last_time"] = ts
                current["last_text"] = item.get("text") or ""
                current["contact_name"] = item.get("contact_name") or ""
                current["sender_name"] = item.get("sender_name") or ""
            read_ts, read_id = reads.get(peer, (0, ""))
            if author != self_wxid and (
                ts > read_ts or (ts == read_ts and read_id and msg_id > read_id)
            ):
                current["unread"] += 1
        self.conn.execute("DELETE FROM conversations")
        self.conn.executemany(
            """
            INSERT INTO conversations (
                peer, kind, last_msg_id, last_time, last_text, contact_name, sender_name, total, unread
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    item["peer"],
                    item["kind"],
                    item["last_msg_id"],
                    item["last_time"],
                    item["last_text"],
                    item["contact_name"],
                    item["sender_name"],
                    item["total"],
                    item["unread"],
                )
                for item in agg.values()
            ],
        )
        self.conn.commit()

    def _touch_conversation_locked(self, row: dict, self_wxid: str = "") -> None:
        self_wxid = self._self_wxid(self_wxid)
        peer, author = self._peer_author(row, self_wxid)
        if not peer:
            return
        ts = int(row.get("create_time") or 0)
        msg_id = str(row.get("msg_id") or "")
        unread_inc = 1 if author and author != self_wxid else 0
        existing = self.conn.execute(
            "SELECT last_time, last_msg_id, total, unread FROM conversations WHERE peer=?",
            (peer,),
        ).fetchone()
        if existing is None:
            self.conn.execute(
                """
                INSERT INTO conversations (
                    peer, kind, last_msg_id, last_time, last_text, contact_name, sender_name, total, unread
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    peer,
                    self._peer_kind(peer),
                    msg_id,
                    ts,
                    row.get("text") or "",
                    row.get("contact_name") or "",
                    row.get("sender_name") or "",
                    unread_inc,
                ),
            )
            return
        newer = ts > int(existing["last_time"] or 0) or (
            ts == int(existing["last_time"] or 0) and msg_id > str(existing["last_msg_id"] or "")
        )
        if newer:
            self.conn.execute(
                """
                UPDATE conversations
                SET last_msg_id=?, last_time=?, last_text=?, contact_name=?, sender_name=?,
                    total=total+1, unread=unread+?
                WHERE peer=?
                """,
                (
                    msg_id,
                    ts,
                    row.get("text") or "",
                    row.get("contact_name") or "",
                    row.get("sender_name") or "",
                    unread_inc,
                    peer,
                ),
            )
            return
        self.conn.execute(
            "UPDATE conversations SET total=total+1, unread=unread+? WHERE peer=?",
            (unread_inc, peer),
        )

    def list_peers(self, kind: str, self_wxid: str) -> list:
        self._ensure_conversations(self_wxid)
        peer_filter = self._peer_filter_sql(kind, "c.peer")
        with self.lock:
            rows = self.conn.execute(
                f"""
                SELECT c.peer, c.last_text AS text, c.contact_name,
                       CASE WHEN m.msg_type IN (
                         '10000','10002','sysmsgtemplate','pat','revokemsg','secmsg',
                         'ilinkvoip','voipmt','mmchatroomtopmsg','roomtoolstips'
                       ) THEN '' ELSE c.sender_name END AS sender_name,
                       c.last_time AS create_time, c.total, c.unread
                FROM conversations c
                LEFT JOIN messages m ON m.msg_id = c.last_msg_id
                WHERE c.peer != '' AND {peer_filter}
                ORDER BY c.last_time DESC, c.last_msg_id DESC
                """
            ).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["unread"] = int(item.get("unread") or 0)
            out.append(item)
        return out

    def mark_read(self, peer: str, self_wxid: str = "") -> dict:
        peer = (peer or "").strip()
        if not peer:
            return {"ok": False, "message": "缺少 peer"}
        where, args = self._peer_messages_clause(peer)
        with self.lock:
            row = self.conn.execute(
                f"""
                SELECT create_time, msg_id FROM messages
                WHERE {where}
                ORDER BY create_time DESC, msg_id DESC
                LIMIT 1
                """,
                args,
            ).fetchone()
            if row:
                ts = int(row["create_time"] or 0)
                msg_id = str(row["msg_id"] or "")
            else:
                import time
                ts = int(time.time())
                msg_id = ""
            self.conn.execute(
                """
                INSERT INTO conversation_reads (peer, last_read_ts, last_read_msg_id)
                VALUES (?, ?, ?)
                ON CONFLICT(peer) DO UPDATE SET
                    last_read_ts=excluded.last_read_ts,
                    last_read_msg_id=excluded.last_read_msg_id
                """,
                (peer, ts, msg_id),
            )
            self.conn.execute(
                "UPDATE conversations SET unread=0 WHERE peer=?",
                (peer,),
            )
            self.conn.commit()
        return {"ok": True, "peer": peer, "lastReadTs": ts, "lastReadMsgId": msg_id, "unread": 0}

    def unread_total(self, self_wxid: str) -> int:
        self._ensure_conversations(self_wxid)
        with self.lock:
            row = self.conn.execute(
                "SELECT COALESCE(SUM(unread), 0) AS n FROM conversations"
            ).fetchone()
        return int(row["n"] if row else 0)

    def list_for_peer(self, peer: str, limit: int = 80, before_time: int = 0, before_id: str = "") -> dict:
        limit = min(max(limit, 1), 200)
        where, args = self._peer_messages_clause(peer)
        if before_time:
            if before_id:
                where += " AND (create_time < ? OR (create_time = ? AND msg_id < ?))"
                args.extend([before_time, before_time, before_id])
            else:
                where += " AND create_time < ?"
                args.append(before_time)
        sql = f"""
            SELECT * FROM (
                SELECT * FROM messages WHERE {where}
                ORDER BY create_time DESC, msg_id DESC
                LIMIT ?
            ) ORDER BY create_time ASC, msg_id ASC
        """
        with self.lock:
            rows = list(self.conn.execute(sql, args + [limit + 1]).fetchall())
        # 内层按时间倒序多取 1 条，外层升序后最旧的一条是溢出项
        has_more = len(rows) > limit
        if has_more:
            rows = rows[1:]
        return {"items": [self._public_row(row) for row in rows], "hasMore": has_more}

    def list_messages(self, page: int = 1, size: int = 30, keyword: str = "") -> dict:
        page = max(page, 1)
        size = min(max(size, 1), 100)
        offset = (page - 1) * size
        where = ""
        args: list = []
        if keyword:
            where = "WHERE text LIKE ? OR contact_name LIKE ? OR sender_name LIKE ? OR from_wxid LIKE ?"
            like = f"%{keyword}%"
            args = [like, like, like, like]
        with self.lock:
            total = self.conn.execute(f"SELECT COUNT(*) FROM messages {where}", args).fetchone()[0]
            rows = self.conn.execute(
                f"SELECT * FROM messages {where} ORDER BY create_time DESC, msg_id DESC LIMIT ? OFFSET ?",
                args + [size, offset],
            ).fetchall()
        return {
            "total": total,
            "page": page,
            "size": size,
            "items": [self._public_row(row) for row in rows],
        }

    def raw_message(self, msg_id: str) -> Optional[dict]:
        with self.lock:
            row = self.conn.execute(
                "SELECT msg_id, msg_type, media_path, raw_xml, create_time, from_wxid, to_wxid FROM messages WHERE msg_id=?",
                (str(msg_id),),
            ).fetchone()
        return dict(row) if row else None

    def get(self, msg_id: str) -> Optional[dict]:
        with self.lock:
            row = self.conn.execute(
                "SELECT * FROM messages WHERE msg_id=?", (str(msg_id),)
            ).fetchone()
        return self._public_row(row) if row else None

    def _public_row(self, row: sqlite3.Row) -> dict:
        item = dict(row)
        media = item.get("media_path") or ""
        item["mediaUrl"] = config.account_url("/admin/media/" + media.replace("\\", "/")) if media else ""
        try:
            from admin.message_rich import build_rich
            rich = build_rich(
                item.get("msg_type"),
                item.get("raw_xml") or "",
                item.get("text") or "",
                item.get("mediaUrl") or "",
            )
            if rich:
                # 图片消息即使摘要是 [图片]，也按图片展示，不走表情分支
                if str(item.get("msg_type") or "") == "3" or (item.get("mediaUrl") or "").find("/chat_images/") >= 0:
                    rich = None
            if rich:
                # 自定义表情走本机地址：打开会话时再下载，过期的由前端退回文字
                if rich.get("kind") == "emoji" and str(item.get("msg_type") or "") in ("47", "8"):
                    local = item.get("mediaUrl") or ""
                    rich["url"] = local or config.account_url("/admin/media/sticker/" + str(item.get("msg_id") or ""))
                    if local:
                        rich["mediaUrl"] = local
                if rich.get("kind") == "hongbao":
                    send_id = str(rich.get("sendId") or "")
                    if send_id and self.hongbao_status(send_id) == "ok":
                        rich["desc"] = "已领取"
                if rich.get("kind") == "video":
                    rich["thumb"] = config.account_url(
                        "/admin/media/video-thumb/" + str(item.get("msg_id") or "")
                    )
                item["rich"] = rich
        except Exception:
            pass
        item.pop("raw_xml", None)
        return item


    def save_hongbao(self, row: dict) -> None:
        status = row.get("status") or "failed"
        send_id = (row.get("send_id") or "").strip()
        with self.lock:
            if send_id:
                exists = self.conn.execute(
                    "SELECT 1 FROM hongbao WHERE send_id=? AND status=? LIMIT 1",
                    (send_id, status),
                ).fetchone()
                if exists:
                    return
            self.conn.execute(
                """
                INSERT INTO hongbao (
                    created_at, status, send_id, chatroom_id, chatroom_name,
                    sender_wxid, sender_name, amount, total_amount, rec_num, total_num, message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(row.get("created_at") or 0),
                    status,
                    send_id,
                    row.get("chatroom_id") or "",
                    row.get("chatroom_name") or "",
                    row.get("sender_wxid") or "",
                    row.get("sender_name") or "",
                    int(row.get("amount") or 0),
                    int(row.get("total_amount") or 0),
                    int(row.get("rec_num") or 0),
                    int(row.get("total_num") or 0),
                    row.get("message") or "",
                ),
            )
            self.conn.commit()

    def list_hongbao(self, status: str = "", page: int = 1, size: int = 50) -> dict:
        page = max(page, 1)
        size = min(max(size, 1), 100)
        where = ""
        args: list = []
        if status:
            where = "WHERE status=?"
            args.append(status)
        with self.lock:
            total = self.conn.execute(f"SELECT COUNT(*) FROM hongbao {where}", args).fetchone()[0]
            rows = self.conn.execute(
                f"SELECT * FROM hongbao {where} ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?",
                args + [size, (page - 1) * size],
            ).fetchall()
        return {
            "total": total,
            "page": page,
            "size": size,
            "items": [self._hongbao_public(row) for row in rows],
        }

    def hongbao_status(self, send_id: str) -> str:
        send_id = (send_id or "").strip()
        if not send_id:
            return ""
        with self.lock:
            row = self.conn.execute(
                "SELECT status FROM hongbao WHERE send_id=? ORDER BY created_at DESC, id DESC LIMIT 1",
                (send_id,),
            ).fetchone()
        return str(row["status"] or "") if row else ""

    def hongbao_stats(self) -> dict:
        import datetime

        start = datetime.datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        today_ts = int(start.timestamp())
        with self.lock:
            total = self.conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM hongbao WHERE status='ok'"
            ).fetchone()
            today = self.conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(amount), 0) FROM hongbao WHERE status='ok' AND created_at>=?",
                (today_ts,),
            ).fetchone()
            groups = self.conn.execute(
                """
                SELECT chatroom_name, chatroom_id, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS amt
                FROM hongbao WHERE status='ok'
                GROUP BY chatroom_id
                ORDER BY amt DESC
                LIMIT 8
                """
            ).fetchall()
            days = self.conn.execute(
                """
                SELECT date(created_at, 'unixepoch', 'localtime') AS day,
                       COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS amt
                FROM hongbao WHERE status='ok'
                GROUP BY day
                ORDER BY day DESC
                LIMIT 14
                """
            ).fetchall()
        return {
            "todayCount": today[0],
            "todayAmount": today[1],
            "todayAmountYuan": f"{int(today[1]) / 100:.2f}",
            "totalCount": total[0],
            "totalAmount": total[1],
            "totalAmountYuan": f"{int(total[1]) / 100:.2f}",
            "byGroup": [
                {
                    "name": row["chatroom_name"] or row["chatroom_id"],
                    "count": row["cnt"],
                    "amountYuan": f"{int(row['amt']) / 100:.2f}",
                }
                for row in groups
            ],
            "byDay": [
                {
                    "day": row["day"],
                    "count": row["cnt"],
                    "amountYuan": f"{int(row['amt']) / 100:.2f}",
                }
                for row in days
            ],
        }

    @staticmethod
    def _hongbao_public(row: sqlite3.Row) -> dict:
        item = dict(row)
        item["amountYuan"] = f"{int(item.get('amount') or 0) / 100:.2f}"
        item["totalAmountYuan"] = f"{int(item.get('total_amount') or 0) / 100:.2f}"
        return item

    def save_friend_request(self, row: dict) -> None:
        v1 = (row.get("v1") or "").strip()
        if not v1:
            return
        with self.lock:
            self.conn.execute(
                """
                INSERT INTO friend_requests (
                    created_at, from_wxid, from_nickname, content, v1, v2, scene, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
                ON CONFLICT(v1) DO UPDATE SET
                    created_at=excluded.created_at,
                    from_wxid=excluded.from_wxid,
                    from_nickname=excluded.from_nickname,
                    content=excluded.content,
                    v2=excluded.v2,
                    scene=excluded.scene,
                    status='pending'
                """,
                (
                    int(row.get("created_at") or 0),
                    row.get("from_wxid") or "",
                    row.get("from_nickname") or "",
                    row.get("content") or "",
                    v1,
                    row.get("v2") or "",
                    int(row.get("scene") or 0),
                ),
            )
            self.conn.commit()

    def list_friend_requests(self, status: str = "pending") -> list:
        with self.lock:
            if status:
                rows = self.conn.execute(
                    "SELECT * FROM friend_requests WHERE status=? ORDER BY created_at DESC, id DESC",
                    (status,),
                ).fetchall()
            else:
                rows = self.conn.execute(
                    "SELECT * FROM friend_requests ORDER BY created_at DESC, id DESC LIMIT 200"
                ).fetchall()
        return [dict(row) for row in rows]

    def update_friend_request(self, request_id: int, status: str) -> bool:
        with self.lock:
            cur = self.conn.execute(
                "UPDATE friend_requests SET status=? WHERE id=?",
                (status, int(request_id)),
            )
            self.conn.commit()
            return cur.rowcount > 0


class _StoreProxy:
    def __getattr__(self, name):
        from admin.accounts import current
        return getattr(current().store, name)


message_store = _StoreProxy()

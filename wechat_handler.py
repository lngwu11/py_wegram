import asyncio
import datetime
import random
import re
import threading
import traceback
from asyncio import Queue
from typing import Dict, Any, Optional

from loguru import logger

import config
from api import wechat_contacts, wechat_tenpay
from config import LOCALE as locale
from plugins.registry import enabled, get_config
from utils import message_formatter, caichengyu, filehelper
from utils.wecom_notify import send_text as wecom_send_text
from admin.archive import archive_incoming, archive_names
from utils.contact_manager import contact_manager
from utils.group_manager import group_manager

black_list = ['open_chat', 'bizlivenotify', 'qy_chat_update', 74, 'paymsg']


def _hongbao_send_id(xml: str) -> str:
    match = re.search(r"sendid=([^&\"'\s]+)", xml or "", re.I)
    return match.group(1) if match else ""


def _clip(text: str, limit: int = 200) -> str:
    text = (text or "").replace("\n", " ").strip()
    if len(text) <= limit:
        return text
    return text[:limit] + "…"


def format_log_content(msg_type, content, push_content: str = "") -> str:
    """日志用内容摘要：文本可读，媒体只保留关键字段。"""
    if isinstance(content, str):
        return _clip(content)

    if not isinstance(content, dict):
        return _clip(push_content) or f"[{locale.type(msg_type) or msg_type}]"

    msg = content.get("msg") or {}
    if msg_type == 3 or (isinstance(msg, dict) and "img" in msg):
        img = msg.get("img") or {}
        if isinstance(img, dict) and img:
            w = img.get("cdnthumbwidth") or "?"
            h = img.get("cdnthumbheight") or "?"
            size = img.get("length") or "?"
            md5 = (img.get("md5") or "")[:16]
            return f"[图片] {size}B md5={md5} {w}x{h}"

    if msg_type == 43 or (isinstance(msg, dict) and "videomsg" in msg):
        video = msg.get("videomsg") or {}
        if isinstance(video, dict) and video:
            play = video.get("playlength") or "?"
            size = video.get("length") or "?"
            md5 = (video.get("md5") or "")[:16]
            return f"[视频] {play}s {size}B md5={md5}"

    if msg_type in (47, 8) or (isinstance(msg, dict) and "emoji" in msg):
        emoji = msg.get("emoji") or {}
        if isinstance(emoji, dict) and emoji:
            md5 = (emoji.get("md5") or "")[:16]
            size = emoji.get("len") or "?"
            return f"[表情] md5={md5} {size}B"

    appmsg = msg.get("appmsg") if isinstance(msg, dict) else None
    if isinstance(appmsg, dict):
        app_type = str(appmsg.get("type") or msg_type)
        title = appmsg.get("title") or ""
        if isinstance(title, dict):
            title = ""
        if app_type == "6" or msg_type == 6:
            attach = appmsg.get("appattach") or {}
            if not isinstance(attach, dict):
                attach = {}
            ext = attach.get("fileext") or ""
            size = attach.get("totallen") or "?"
            name = title or "未命名"
            if ext and not str(name).endswith(f".{ext}"):
                name = f"{name}.{ext}"
            return f"[文件] {_clip(str(name), 80)} {size}B"
        if app_type == "57" or msg_type == 57:
            refer = appmsg.get("refermsg") or {}
            if not isinstance(refer, dict):
                refer = {}
            who = refer.get("displayname") or refer.get("chatusr") or ""
            ref = refer.get("content") or ""
            if isinstance(ref, str) and ref.lstrip().startswith("<?xml"):
                ref = "[媒体]"
            return f"[引用] {_clip(str(title), 80)} ← {_clip(f'{who}: {ref}', 100)}"
        if title:
            return f"[{locale.type(msg_type) or '应用消息'}] {_clip(str(title), 120)}"

    if msg_type == "revokemsg" or "sysmsg" in content:
        sysmsg = content.get("sysmsg") or {}
        if isinstance(sysmsg, dict):
            revoke = sysmsg.get("revokemsg") or {}
            if isinstance(revoke, dict) and revoke.get("replacemsg"):
                return _clip(str(revoke.get("replacemsg")), 120)

    if push_content:
        return _clip(push_content)
    return f"[{locale.type(msg_type) or msg_type}]"


# 提取回调信息 - 保持同步，纯数据处理
def extract_message(data):
    try:
        # 提取所需字段
        message_info = {
            'MsgId': data.get('MsgId'),
            'NewMsgId': data.get('NewMsgId'),
            'FromUserName': data.get('FromUserName', {}).get('string', ''),
            'ToUserName': data.get('ToUserName', {}).get('string', ''),
            'MsgType': data.get('MsgType'),
            'Content': data.get('Content', {}).get('string', ''),
            'PushContent': (
                data.get('PushContent', {}).get('string', '')
                if isinstance(data.get('PushContent'), dict)
                else (data.get('PushContent') or '')
            ),
            'CreateTime': data.get('CreateTime'),
        }

        return message_info

    except Exception as e:
        logger.error(f"提取消息信息失败: {e}")
        return None


async def _get_contact_info(wxid: str, content: dict, push_content: str) -> tuple:
    """获取联系人显示信息，处理特殊情况"""
    from utils.contact_manager import is_placeholder_name

    # 先读取已保存的联系人
    contact_saved = await contact_manager.get_contact(wxid)
    if contact_saved:
        contact_name = contact_saved.get("name") or ""
        avatar_url = contact_saved.get("avatarLink") or ""
    else:
        contact_name = ""
        avatar_url = ""

    # 本地没有、仍是微信_/企微_、或无真实头像：主动查 wechat861 并写回
    from api.wechat_contacts import is_placeholder_avatar
    need_refresh = (
        (not contact_saved)
        or is_placeholder_name(contact_name, wxid)
        or is_placeholder_avatar(avatar_url)
    )
    if need_refresh:
        room = wxid if wxid.endswith("@chatroom") else ""
        refreshed = await contact_manager.refresh_placeholder_contact(wxid, chatroom=room)
        if refreshed:
            contact_name = refreshed.get("name") or contact_name
            avatar_url = refreshed.get("avatarLink") or avatar_url

    # 接口仍给不出昵称时，用本地群成员/历史消息/日志，以及 PushContent
    if is_placeholder_name(contact_name, wxid):
        from utils.display_name import resolve_display_name

        contact_name = await resolve_display_name(
            wxid, stored=contact_name, push_content=push_content or "", refresh=False
        )

    # 服务通知
    if wxid == "service_notification":
        contact_name = (
                content.get('msg', {}).get('appinfo', {}).get('appname') or
                content.get('msg', {}).get('appmsg', {}).get('mmreader', {}).get('publisher', {}).get('nickname') or
                content.get('msg', {}).get('appmsg', {}).get('mmreader', {}).get('category', {}).get('name') or
                content.get('msg', {}).get('appmsg', {}).get('mmreader', {}).get('category', {}).get('item', {}).get('sources', {}).get('source', {}).get('name') or
                ''
        )

    return contact_name, avatar_url


async def _get_sender_info(from_wxid: str, sender_wxid: str, contact_name: str = "") -> str:
    from utils.contact_manager import is_placeholder_name

    if sender_wxid == from_wxid:  # 私聊
        sender_name = contact_name
    else:  # 群聊
        from api.wechat_contacts import is_placeholder_avatar

        contact_saved = await contact_manager.get_contact(sender_wxid)
        saved_name = (contact_saved or {}).get("name") or ""
        saved_avatar = (contact_saved or {}).get("avatarLink") or ""
        if (
            contact_saved
            and not is_placeholder_name(saved_name, sender_wxid)
            and not is_placeholder_avatar(saved_avatar)
        ):
            sender_name = contact_saved["name"]
        else:
            room = from_wxid if str(from_wxid).endswith("@chatroom") else ""
            refreshed = await contact_manager.refresh_placeholder_contact(sender_wxid, chatroom=room)
            if refreshed and not is_placeholder_name(refreshed.get("name") or "", sender_wxid):
                sender_name = refreshed["name"]
            else:
                sender_name = await group_manager.get_display_name(from_wxid, sender_wxid)
                if not sender_name:
                    from utils.display_name import local_display_name

                    sender_name = local_display_name(sender_wxid) or (refreshed or contact_saved or {}).get("name") or "未知用户"

    return sender_name


def _conversation_peer(from_wxid: str, to_wxid: str) -> str:
    self_wxid = (config.WXID or "").strip()
    if str(from_wxid or "").endswith("@chatroom"):
        return from_wxid
    if self_wxid and from_wxid == self_wxid:
        return to_wxid
    return from_wxid


def _receive_flag(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() not in ("0", "false", "no", "off")
    if value is None:
        return True
    return bool(value)


async def _contact_receive_enabled(from_wxid: str, to_wxid: str) -> bool:
    """联系人未建档时默认收录；关闭 isReceive 后该会话不再入库。"""
    peer = _conversation_peer(from_wxid, to_wxid)
    if not peer:
        return True
    contact = await contact_manager.get_contact(peer)
    if not contact:
        return True
    return _receive_flag(contact.get("isReceive", True))


async def _get_chat(from_wxid: str) -> Optional[int]:
    """获取或创建聊天群组"""
    # 读取contact映射
    contact_dic = await contact_manager.get_contact(from_wxid)

    if contact_dic and not contact_dic["isReceive"]:
        return None

    # 检查是否已有有效的chatId
    if contact_dic and contact_dic["isReceive"] and contact_dic["chatId"] != -9999999999:
        return contact_dic["chatId"]

    return None


async def process_callback_message(message_data: Dict[str, Any]) -> None:
    """处理微信回调消息"""
    try:
        message_info = extract_message(message_data)
        if not message_info:
            logger.error("提取消息信息失败")
            return

        # 忽略微信官方信息
        if message_info["FromUserName"] == "weixin":
            return

        from admin.accounts import current_id
        message_info["_account_id"] = current_id()
        await message_processor.add_message_async(message_info)

    except Exception as e:
        logger.error(f"消息处理失败: {e}", exc_info=True)


async def _process_message_async(message_info: Dict[str, Any]) -> None:
    """异步处理单条消息"""
    try:
        # ========== 消息基础信息解析 ==========
        msg_type = int(message_info['MsgType'])
        msg_id = message_info['MsgId']
        new_msg_id = message_info['NewMsgId']
        from_wxid = message_info['FromUserName']
        to_wxid = message_info['ToUserName']
        content = message_info['Content']
        push_content = message_info['PushContent']
        create_time = message_info['CreateTime']

        # 处理服务通知
        if from_wxid.endswith('@app'):
            from_wxid = "service_notification"

        # 处理群聊消息格式（兼容 \n 与 \r\n）
        if from_wxid.endswith('@chatroom'):
            if isinstance(content, str):
                content = content.replace('\r\n', '\n')
            if isinstance(content, str) and ':\n' in content:
                sender_part, content_part = content.split('\n', 1)
                sender_wxid = sender_part.rstrip(':')
                content = content_part
            else:
                sender_wxid = message_info['FromUserName'] if message_info['FromUserName'] == config.WXID else ""
        else:
            sender_wxid = from_wxid

        # logger.info(f"from_wxid: {from_wxid} to_wxid: {to_wxid}")

        # 转发自己的消息
        # if from_wxid == config.WXID:
        #     from_wxid = to_wxid

        raw_xml = content if isinstance(content, str) else ""
        original_type = msg_type

        # ========== 特殊消息类型处理 ==========
        # 微信上打开联系人对话
        if msg_type == 51:
            msg_type = "open_chat"

        # 处理非文本消息：仅在内容像 XML 时解析；纯文本直接保留
        if (
            msg_type not in (1, 10000, "open_chat")
            and isinstance(content, str)
            and "<" in content
            and ">" in content
        ):
            parsed = message_formatter.xml_to_json(content)
            if isinstance(parsed, dict):
                content = parsed
                try:
                    if msg_type == 49:  # App消息
                        msg_type = int(content['msg']['appmsg']['type'])
                    elif msg_type == 50:  # 通话信息
                        msg_type = content['voipmsg']['type']
                    elif msg_type == 10002:  # 系统信息
                        msg_type = content['sysmsg']['type']
                except Exception as e:
                    logger.warning(f"解析消息子类型失败: {e}")

        skip_archive = (
            from_wxid.endswith('@placeholder_foldgroup')
            or from_wxid == 'notification_messages'
            or msg_type in black_list
        )
        from admin.accounts import receive_messages_enabled
        collect = receive_messages_enabled()
        peer_collect = False
        if collect and not skip_archive:
            peer_collect = await _contact_receive_enabled(from_wxid, to_wxid)
        if peer_collect:
            try:
                await archive_incoming(
                    msg_id, new_msg_id, msg_type, original_type,
                    from_wxid, to_wxid, sender_wxid, create_time,
                    content, push_content, raw_xml,
                )
            except Exception as e:
                logger.error(f"归档消息失败: {e}")

        # ========== 获取联系人和发送者信息（日志与业务共用） ==========
        need_names = peer_collect or (
            msg_type == 2001 and from_wxid.endswith("@chatroom") and enabled("qhb")
        )
        contact_name, avatar_url = "", ""
        sender_name = ""
        if need_names:
            contact_name, avatar_url = await _get_contact_info(from_wxid, content, push_content)
            sender_name = await _get_sender_info(from_wxid, sender_wxid, contact_name)
        if peer_collect:
            try:
                await archive_names(msg_id, contact_name, sender_name)
            except Exception as e:
                logger.error(f"更新消息名称失败: {e}")

        # open_chat 等黑名单噪音：不入库也不打日志；公众号链接仍跳过刷屏
        if peer_collect and not (locale.type(msg_type) == "链接" and from_wxid.startswith('gh_')):
            msg_time = datetime.datetime.fromtimestamp(int(create_time)).strftime("%Y-%m-%d %H:%M:%S")
            preview = format_log_content(msg_type, content, push_content)
            logger.info(
                f"【{locale.type(msg_type)}】{msg_time} "
                f"{contact_name}[{from_wxid}]-{sender_name}[{sender_wxid}]:"
                f"{preview}"
            )

        # ========== 早期过滤不需要处理的消息 ==========
        if (skip_archive or
                (sender_wxid == config.WXID and msg_type == "revokemsg")):  # 自己撤回的消息
            return

        if peer_collect and msg_type == 37:
            try:
                raw = message_info.get("Content") or ""
                if isinstance(raw, dict):
                    raw = str(raw)
                v1 = (re.search(r'encryptusername="([^"]+)"', raw, re.I) or re.search(r"encryptusername='([^']+)'", raw, re.I))
                v2 = (re.search(r'ticket="([^"]+)"', raw, re.I) or re.search(r"ticket='([^']+)'", raw, re.I))
                scene_m = re.search(r'scene="(\d+)"', raw, re.I)
                nick_m = re.search(r'fromnickname="([^"]*)"', raw, re.I)
                wxid_m = re.search(r'fromusername="([^"]*)"', raw, re.I)
                content_m = re.search(r'content="([^"]*)"', raw, re.I)
                if v1 and v2:
                    from admin.store import message_store
                    message_store.save_friend_request({
                        "created_at": int(create_time or datetime.datetime.now().timestamp()),
                        "from_wxid": wxid_m.group(1) if wxid_m else from_wxid,
                        "from_nickname": nick_m.group(1) if nick_m else "",
                        "content": content_m.group(1) if content_m else "",
                        "v1": v1.group(1),
                        "v2": v2.group(1),
                        "scene": int(scene_m.group(1)) if scene_m else 0,
                    })
            except Exception as e:
                logger.error(f"记录好友申请失败: {e}")

        if msg_type == 2001 and from_wxid.endswith('@chatroom') and enabled("qhb"):

            # 过滤不抢的群
            if all(name not in contact_name for name in (get_config("qhb").get("blacklist") or [])):
                await asyncio.sleep(random.randint(1, 3))
                logger.warning("~~~~~抢hb~~~~~~~")
                hb = await wechat_tenpay.auto_hong_bao(from_wxid, message_info['Content'])
                status = (hb or {}).get("status") or "failed"
                prefix = f"群[{contact_name}]-[{sender_name}]"
                if status == "ok":
                    notify_msg = (
                        f"{prefix} 抢红包成功 "
                        f"金额:{hb.get('amount_yuan')}/{hb.get('total_amount_yuan')}元 "
                        f"已领:{hb.get('rec_num')}/{hb.get('total_num')}个"
                    )
                elif status == "skipped":
                    notify_msg = f"{prefix} 红包已跳过 原因:{hb.get('message') or '未知'}"
                else:
                    notify_msg = f"{prefix} 抢红包失败 原因:{hb.get('message') or '未知'}"
                logger.info(notify_msg)
                wecom_send_text(notify_msg)
                try:
                    from admin.store import message_store
                    message_store.save_hongbao({
                        "created_at": int(create_time or datetime.datetime.now().timestamp()),
                        "status": status,
                        "send_id": _hongbao_send_id(message_info.get("Content") or ""),
                        "chatroom_id": from_wxid,
                        "chatroom_name": contact_name,
                        "sender_wxid": sender_wxid,
                        "sender_name": sender_name,
                        "amount": (hb or {}).get("amount") or 0,
                        "total_amount": (hb or {}).get("total_amount") or 0,
                        "rec_num": (hb or {}).get("rec_num") or 0,
                        "total_num": (hb or {}).get("total_num") or 0,
                        "message": (hb or {}).get("message") or "",
                    })
                except Exception as e:
                    logger.error(f"记录抢红包失败: {e}")

        elif msg_type == 1:
            """处理文本消息"""

            if peer_collect and to_wxid == "filehelper" and content.startswith('/'):
                await filehelper.handle_cmd(content, to_wxid)

            # 处理成语
            if enabled("ccy") and sender_wxid in (get_config("ccy").get("saveimg_wxids") or []):
                caichengyu.handle_text(content)

        elif msg_type == 3:
            """处理图片消息"""

            # 处理成语
            if enabled("ccy") and sender_wxid in (get_config("ccy").get("saveimg_wxids") or []):
                await caichengyu.handle_image(msg_id, from_wxid, content)

        # 获取群组
        chat_id = await _get_chat(from_wxid)
        if not chat_id:
            return

        # ========== 设置发送者显示格式 ==========
        # 获取联系人信息用于显示
        contact_dic = await contact_manager.get_contact(from_wxid)

        # 设置发送者显示名称
        if "chatroom" in from_wxid or contact_dic["isGroup"]:
            sender_name = f"<blockquote expandable>{sender_name}: </blockquote>"
        else:
            sender_name = ""

    except Exception as e:
        logger.error(f"异步消息处理失败: {e}", exc_info=True)
        traceback.print_exc()  # 打印完整堆栈信息


class MessageProcessor:
    def __init__(self):
        self.queue = None
        self.loop = None
        self._shutdown = False
        self._task = None
        self._init_complete = asyncio.Event()
        self._init_async_env()

    def _init_async_env(self):
        """在后台线程中初始化异步环境"""

        def run_async():
            self.loop = asyncio.new_event_loop()
            asyncio.set_event_loop(self.loop)
            self.queue = Queue(maxsize=1000)

            # 启动队列处理器
            self._task = self.loop.create_task(self._process_queue())
            logger.info("消息处理器已启动")

            # 标记初始化完成
            self.loop.call_soon_threadsafe(self._init_complete.set)

            # 运行事件循环
            try:
                self.loop.run_forever()
            except Exception as e:
                logger.error(f"消息处理器事件循环异常: {e}")

        thread = threading.Thread(target=run_async, daemon=True)
        thread.start()

    async def _process_queue(self):
        """处理队列中的消息"""
        while not self._shutdown:
            try:
                # 等待消息
                message = await asyncio.wait_for(self.queue.get(), timeout=1.0)

                # 处理消息。队列跑在独立线程，账号上下文要在这里重新绑定。
                from admin import accounts
                account_id = ""
                if isinstance(message, dict):
                    account_id = str(message.pop("_account_id", "") or "")
                token = accounts.bind(account_id) if account_id else None
                try:
                    await _process_message_async(message)
                finally:
                    if token is not None:
                        accounts.reset(token)
                self.queue.task_done()

            except asyncio.TimeoutError:
                continue
            except Exception as e:
                logger.error(f"处理消息失败: {e}", exc_info=True)

    def add_message(self, message_info: Dict[str, Any]):
        """添加消息到队列 - 同步版本（兼容性）"""
        if not self.loop or not self.queue:
            logger.error("处理器未就绪")
            return

        # 线程安全地添加消息
        try:
            self.loop.call_soon_threadsafe(
                self.queue.put_nowait, message_info
            )
        except Exception as e:
            logger.error(f"添加消息到队列失败: {e}")

    async def add_message_async(self, message_info: Dict[str, Any]):
        """添加消息到队列"""
        # 等待初始化完成
        if not self._init_complete.is_set():
            await asyncio.wait_for(self._init_complete.wait(), timeout=5.0)

        if not self.queue:
            logger.error("处理器未就绪")
            return

        try:
            # 如果在同一个事件循环中，直接添加
            if asyncio.get_event_loop() == self.loop:
                await self.queue.put(message_info)
            else:
                # 跨线程调用
                future = asyncio.run_coroutine_threadsafe(
                    self.queue.put(message_info), self.loop
                )
                await asyncio.wrap_future(future)
        except Exception as e:
            logger.error(f"异步添加消息到队列失败: {e}")

    async def shutdown(self):
        """优雅关闭处理器"""
        logger.info("正在关闭消息处理器...")
        self._shutdown = True

        if self.queue:
            # 等待队列处理完成
            try:
                await asyncio.wait_for(self.queue.join(), timeout=10.0)
            except asyncio.TimeoutError:
                logger.warning("等待队列处理完成超时")

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)

        logger.info("消息处理器已关闭")

    def get_queue_size(self) -> int:
        """获取队列大小"""
        if self.queue:
            return self.queue.qsize()
        return 0


# 全局实例
message_processor = MessageProcessor()

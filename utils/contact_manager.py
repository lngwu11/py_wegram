import asyncio
import json
import os
import time
from typing import Dict, Optional

from loguru import logger

import config
from admin.db import import_json_once, load_contacts, replace_contacts
from api import wechat_contacts
from api.wechat_api import wechat_api
from api.wechat_contacts import is_placeholder_avatar

# 占位名刷新冷却，避免同一 wxid 被列表/消息反复打爆 USER_INFO
_PLACEHOLDER_REFRESH_COOLDOWN = 600
_last_placeholder_refresh: Dict[str, float] = {}
_last_self_profile_refresh = 0.0


def is_placeholder_name(name: str, wxid: str = "") -> bool:
    text = (name or "").strip()
    if not text:
        return True
    if text.startswith("微信_") or text.startswith("企微_"):
        return True
    if wxid and text in (wxid, f"微信_{wxid}", f"企微_{wxid}"):
        return True
    return False


# 异步版本的ContactManager类
class ContactManager:
    def __init__(self):
        self.contacts = []
        self.wxid_to_contact = {}
        self.chatid_to_wxid = {}
        self.contact_file_path = config.runtime_path("contact.json")
        self._loaded = False
        self._last_placeholder_refresh: Dict[str, float] = {}
        self._last_self_profile_refresh = 0.0

        # 初始加载联系人（同步方式，用于初始化）
        self._load_contacts_sync()

    def _reindex(self):
        self.wxid_to_contact = {contact["wxId"]: contact for contact in self.contacts if contact.get("wxId")}
        self.chatid_to_wxid = {
            contact["chatId"]: contact["wxId"]
            for contact in self.contacts
            if contact.get("wxId") and "chatId" in contact
        }

    def _load_contacts_sync(self):
        """从数据库加载联系人。库为空时导入 contact.json。"""
        try:
            import_json_once(self.contact_file_path, None, replace_contacts, lambda: not load_contacts())
            self.contacts = load_contacts()
            self._reindex()
            self._loaded = True
            logger.info(f"联系人已从数据库加载，共 {len(self.contacts)} 个")
        except Exception as e:
            logger.error(f"读取联系人失败: {e}")
            self.contacts = []
            self.wxid_to_contact = {}
            self.chatid_to_wxid = {}
            self._loaded = True

    async def load_contacts(self):
        if self._loaded:
            return
        self._load_contacts_sync()

    async def _save_contacts(self):
        """保存联系人到数据库"""
        try:
            replace_contacts(self.contacts)
            self._reindex()
        except Exception as e:
            logger.error(f"保存联系人失败: {e}")
            raise

    async def delete_contact(self, wxid: str) -> bool:
        """删除联系人信息"""
        try:
            # 先加载最新的联系人信息
            await self.load_contacts()

            # 检查联系人是否存在
            if wxid not in self.wxid_to_contact:
                logger.warning(f"联系人不存在: {wxid}")
                return False

            # 获取要删除的联系人信息
            contact_to_delete = self.wxid_to_contact[wxid]
            chat_id = contact_to_delete.get("chatId")

            # 从内存中删除
            self.contacts = [contact for contact in self.contacts if contact["wxId"] != wxid]
            del self.wxid_to_contact[wxid]

            # 如果有chatId，也从映射中删除
            if chat_id and chat_id in self.chatid_to_wxid:
                del self.chatid_to_wxid[chat_id]

            # 保存到文件
            await self._save_contacts()

            return True

        except Exception as e:
            logger.error(f"删除联系人失败: {wxid}, 错误: {e}")
            return False

    async def delete_contact_by_chatid(self, chat_id: int) -> bool:
        """通过ChatID删除联系人信息"""
        try:
            # 先通过chatId获取wxId
            wxid = await self.get_wxid_by_chatid(chat_id)
            if not wxid:
                logger.warning(f"未找到ChatID对应的联系人: {chat_id}")
                return False

            # 调用删除方法
            return await self.delete_contact(wxid)

        except Exception as e:
            logger.error(f"通过ChatID删除联系人失败: {chat_id}, 错误: {e}")
            return False

    async def update_contact_by_chatid(self, chat_id: int, updates: dict) -> bool:
        """通过ChatID更新联系人的指定字段"""
        try:
            # 先加载最新的联系人信息
            await self.load_contacts()

            # 通过chatId获取wxId
            wxid = self.chatid_to_wxid.get(int(chat_id))
            if not wxid:
                return False

            # 找到联系人在列表中的索引
            contact_index = -1
            for i, contact in enumerate(self.contacts):
                if contact["wxId"] == wxid:
                    contact_index = i
                    break

            if contact_index == -1:
                return False

            # 批量更新字段
            for key, value in updates.items():
                # 特殊处理切换布尔值
                if value == "toggle" and key in ["isReceive", "isGroup"]:
                    current_value = self.contacts[contact_index].get(key, False)
                    value = not current_value
                elif key in ["isReceive", "isGroup"] and isinstance(value, str):
                    # 如果传入字符串，转换为布尔值
                    value = value.lower() in ['true', '1', 'yes', 'on']

                # 更新字段
                self.contacts[contact_index][key] = value
                self.wxid_to_contact[wxid][key] = value

            # 保存到文件
            await self._save_contacts()
            return True

        except Exception as e:
            logger.error(f"更新联系人字段失败 - ChatID: {chat_id}, 更新: {updates}, 错误: {e}")
            return False

    async def search_contacts_by_name(self, username: str = "", label_id: str = "") -> list:
        """根据用户名/标签搜索联系人"""
        try:
            await self.load_contacts()
            username_lower = (username or "").strip().lower()
            label = (label_id or "").strip()
            matching = []
            for contact in self.contacts:
                if label:
                    ids = str(contact.get("labelIds") or "").replace(" ", "").split(",")
                    if label not in ids:
                        continue
                if username_lower:
                    hay = " ".join([
                        str(contact.get("name") or ""),
                        str(contact.get("alias") or ""),
                        str(contact.get("nickname") or ""),
                        str(contact.get("wxId") or ""),
                    ]).lower()
                    if username_lower not in hay:
                        continue
                matching.append(contact)
            return matching
        except Exception as e:
            logger.error(f"搜索联系人失败 - 用户名: {username}, 错误: {e}")
            return []

    async def get_contact(self, wxid):
        """异步获取联系人信息"""
        await self.load_contacts()
        contact = self.wxid_to_contact.get(wxid)
        return contact

    async def refresh_placeholder_contact(
        self, wxid: str, force: bool = False, chatroom: str = ""
    ) -> Optional[Dict]:
        """占位昵称或缺头像时向 wechat861 查一次资料并写回本地。"""
        wxid = (wxid or "").strip()
        if not wxid or wxid in ("filehelper", "notifymessage", "notification_messages", "service_notification"):
            return await self.get_contact(wxid) if wxid else None

        await self.load_contacts()
        existing = self.wxid_to_contact.get(wxid)
        current_name = (existing or {}).get("name") or ""
        current_avatar = (existing or {}).get("avatarLink") or ""
        has_avatar = bool(current_avatar) and not is_placeholder_avatar(current_avatar)
        need = (
            force
            or existing is None
            or is_placeholder_name(current_name, wxid)
            or not has_avatar
        )
        if not need:
            return existing

        now = time.time()
        last = self._last_placeholder_refresh.get(wxid, 0)
        if not force and now - last < _PLACEHOLDER_REFRESH_COOLDOWN:
            return existing
        self._last_placeholder_refresh[wxid] = now

        try:
            user_info = await wechat_contacts.get_user_info(wxid, chatroom=chatroom or "")
        except Exception as e:
            logger.warning(f"占位联系人刷新失败 wxid={wxid}: {e}")
            return existing
        if not user_info:
            return existing

        new_name = (user_info.name or "").strip()
        remark = getattr(user_info, "remark", "") or ""
        nickname = getattr(user_info, "nickname", "") or ""
        label_ids = getattr(user_info, "label_ids", "") or ""
        avatar = user_info.avatar_url or ""
        if is_placeholder_avatar(avatar):
            avatar = ""
        is_group = wxid.endswith("@chatroom")

        # 仍是占位则保留原名（若有），但仍补头像等字段
        if is_placeholder_name(new_name, wxid):
            fallback = f"企微_{wxid[: -len('@openim')]}" if wxid.endswith("@openim") else f"微信_{wxid}"
            new_name = current_name if current_name and not is_placeholder_name(current_name, wxid) else (new_name or current_name or fallback)

        if existing is None:
            fallback = f"企微_{wxid[: -len('@openim')]}" if wxid.endswith("@openim") else f"微信_{wxid}"
            contact = {
                "name": new_name or fallback,
                "wxId": wxid,
                "chatId": -9999999999,
                "isGroup": is_group,
                "isReceive": True,
                "alias": remark,
                "nickname": nickname,
                "labelIds": label_ids,
                "avatarLink": avatar,
            }
            self.contacts.append(contact)
            self.wxid_to_contact[wxid] = contact
            existing = contact
            logger.info(f"占位联系人已补建 wxid={wxid} name={contact['name']}")
        else:
            if new_name and not is_placeholder_name(new_name, wxid):
                existing["name"] = new_name
            if remark:
                existing["alias"] = remark
            if nickname:
                existing["nickname"] = nickname
            if label_ids:
                existing["labelIds"] = label_ids
            if avatar:
                existing["avatarLink"] = avatar
            existing["isGroup"] = is_group
            if not is_placeholder_name(existing.get("name") or "", wxid) or avatar:
                logger.info(f"联系人资料已更新 wxid={wxid} name={existing.get('name')} avatar={'yes' if avatar else 'no'}")

        try:
            await self._save_contacts()
        except Exception as e:
            logger.error(f"占位联系人写库失败 wxid={wxid}: {e}")
        return existing

    def apply_avatar_hint(self, wxid: str, avatar: str, name: str = "") -> bool:
        """用已知头像 URL 补本地联系人（不打 API）。返回是否有变更。"""
        wxid = (wxid or "").strip()
        avatar = (avatar or "").strip()
        if not wxid or not avatar or is_placeholder_avatar(avatar):
            return False
        existing = self.wxid_to_contact.get(wxid)
        old = (existing.get("avatarLink") or "").strip() if existing else ""
        if existing and old and not is_placeholder_avatar(old):
            return False
        if existing is None:
            contact = {
                "name": name or f"微信_{wxid}",
                "wxId": wxid,
                "chatId": -9999999999,
                "isGroup": wxid.endswith("@chatroom"),
                "isReceive": True,
                "alias": "",
                "nickname": name or "",
                "labelIds": "",
                "avatarLink": avatar,
            }
            self.contacts.append(contact)
            self.wxid_to_contact[wxid] = contact
            return True
        existing["avatarLink"] = avatar
        if name and is_placeholder_name(existing.get("name") or "", wxid):
            existing["name"] = name
        return True

    async def ensure_self_profile(self, force: bool = False) -> Optional[Dict]:
        """登录号不在好友列表里，用 GetContractProfile 补本人昵称/头像。"""
        wxid = (config.WXID or config.cfg.service.wxid or "").strip()
        if not wxid:
            return None
        await self.load_contacts()
        existing = self.wxid_to_contact.get(wxid)
        has_avatar = bool((existing or {}).get("avatarLink") or "") and not is_placeholder_avatar(
            (existing or {}).get("avatarLink") or ""
        )
        now = time.time()
        if existing and has_avatar and not force:
            return existing
        if not force and now - self._last_self_profile_refresh < _PLACEHOLDER_REFRESH_COOLDOWN and existing:
            return existing
        self._last_self_profile_refresh = now

        try:
            # GetContractProfile 只读 query wxid，JSON body 不会被控制器解析
            result = await wechat_api("GET_PROFILE", query_params={"wxid": wxid}, timeout=8)
        except Exception as e:
            logger.warning(f"本人资料拉取失败: {e}")
            return existing
        if not isinstance(result, dict) or not result.get("Success"):
            return existing

        data = result.get("Data") or {}
        user_info = data.get("userInfo") or data.get("UserInfo") or {}
        user_ext = data.get("userInfoExt") or data.get("UserInfoExt") or {}
        if not isinstance(user_info, dict):
            user_info = {}
        if not isinstance(user_ext, dict):
            user_ext = {}

        nick = user_info.get("NickName") or user_info.get("nickName") or ""
        if isinstance(nick, dict):
            nick = nick.get("string") or nick.get("String") or nick.get("_text") or ""
        nick = str(nick or "").strip()
        avatar = (
            user_ext.get("BigHeadImgUrl")
            or user_ext.get("bigHeadImgUrl")
            or user_ext.get("SmallHeadImgUrl")
            or user_ext.get("smallHeadImgUrl")
            or ""
        )
        avatar = str(avatar or "").strip()
        if is_placeholder_avatar(avatar):
            avatar = ""

        if not nick and not avatar:
            return existing

        if existing is None:
            contact = {
                "name": nick or wxid,
                "wxId": wxid,
                "chatId": -9999999999,
                "isGroup": False,
                "isReceive": True,
                "alias": "",
                "nickname": nick,
                "labelIds": "",
                "avatarLink": avatar,
            }
            self.contacts.append(contact)
            self.wxid_to_contact[wxid] = contact
            existing = contact
            logger.info(f"本人资料已写入通讯录 name={nick} avatar={'yes' if avatar else 'no'}")
        else:
            if nick:
                existing["name"] = nick
                existing["nickname"] = nick
            if avatar:
                existing["avatarLink"] = avatar
            logger.info(f"本人资料已更新 name={existing.get('name')} avatar={'yes' if existing.get('avatarLink') else 'no'}")

        try:
            await self._save_contacts()
        except Exception as e:
            logger.error(f"本人资料写库失败: {e}")
        return existing

    async def get_wxid_by_chatid(self, chat_id):
        """异步通过chatId获取wxId"""
        await self.load_contacts()
        return self.chatid_to_wxid.get(int(chat_id))

    async def get_contact_by_chatid(self, chat_id):
        """异步通过chatId获取联系人完整信息"""
        wxid = await self.get_wxid_by_chatid(chat_id)
        return await self.get_contact(wxid) if wxid else None

    async def check_existing_mapping(self, wxid: str) -> Optional[Dict]:
        """检查是否已有映射"""
        await self.load_contacts()
        for contact in self.contacts:
            if contact.get('wxId') == wxid and contact.get('chatId'):
                return contact
        return None

    async def save_chat_wxid_mapping(self, wxid: str, name: str, chat_id: int, avatar_url: str = None):
        """保存群组ID和微信ID的映射关系"""
        await self.load_contacts()

        # 检查是否已存在
        for contact in self.contacts:
            if contact.get('wxId') == wxid and contact.get('chatId') == chat_id:
                return

        is_group = wxid.endswith('@chatroom')
        new_contact = {
            "name": name,
            "wxId": wxid,
            "chatId": chat_id,
            "isGroup": is_group,
            "isReceive": True,
            "alias": "",
            "avatarLink": avatar_url
        }

        self.contacts.append(new_contact)
        self.wxid_to_contact[wxid] = new_contact
        self.chatid_to_wxid[chat_id] = wxid

        await self._save_contacts()

    async def sync_from_wechat(self) -> dict:
        """从 wechat861 的好友列表拉取通讯录。"""
        try:
            friend_contacts, chatroom_contacts, gh_contacts = await wechat_contacts.get_friends()
        except Exception as e:
            logger.error(f"获取通讯录失败: {e}")
            return {"ok": False, "message": "没有从 wechat861 取到通讯录", "added": 0, "total": len(self.contacts)}
        # 含公众号 gh_，否则消息页「公众号」分栏没有头像/昵称
        all_contacts = list(friend_contacts) + list(chatroom_contacts) + list(gh_contacts or [])
        if not all_contacts:
            return {"ok": False, "message": "没有从 wechat861 取到通讯录", "added": 0, "total": len(self.contacts)}

        added = 0
        batches = [all_contacts[i:i + 20] for i in range(0, len(all_contacts), 20)]
        for batch_index, batch in enumerate(batches):
            try:
                user_info_dict = await wechat_contacts.get_user_info(batch)
            except Exception as e:
                logger.error(f"处理通讯录批次失败: {e}")
                continue
            if not isinstance(user_info_dict, dict):
                continue
            for wxid, user_info in user_info_dict.items():
                if user_info is None:
                    continue
                existing = self.wxid_to_contact.get(wxid)
                is_group = wxid.endswith("@chatroom")
                avatar = user_info.avatar_url or ""
                if is_placeholder_avatar(avatar):
                    avatar = ""
                if existing is None:
                    contact = {
                        "name": user_info.name,
                        "wxId": wxid,
                        "chatId": -9999999999,
                        "isGroup": is_group,
                        "isReceive": True,
                        "alias": getattr(user_info, "remark", "") or "",
                        "nickname": getattr(user_info, "nickname", "") or "",
                        "labelIds": getattr(user_info, "label_ids", "") or "",
                        "avatarLink": avatar,
                    }
                    self.contacts.append(contact)
                    self.wxid_to_contact[wxid] = contact
                    added += 1
                else:
                    existing["name"] = user_info.name or existing.get("name") or ""
                    existing["isGroup"] = is_group
                    existing["alias"] = getattr(user_info, "remark", "") or existing.get("alias") or ""
                    existing["nickname"] = getattr(user_info, "nickname", "") or existing.get("nickname") or ""
                    existing["labelIds"] = getattr(user_info, "label_ids", "") or existing.get("labelIds") or ""
                    if avatar:
                        existing["avatarLink"] = avatar
            if batch_index < len(batches) - 1:
                await asyncio.sleep(0.2)
        await self._save_contacts()
        return {
            "ok": True,
            "added": added,
            "total": len(self.contacts),
            "gh": len(gh_contacts or []),
            "message": f"已同步 {len(self.contacts)} 个联系人（含公众号 {len(gh_contacts or [])}），新增 {added} 个",
        }

    async def update_contacts_and_sync_to_json(self, chat_id: int = 0):
        return await self.sync_from_wechat()


class _ContactProxy:
    def __getattr__(self, name):
        from admin.accounts import current
        return getattr(current().contacts, name)


contact_manager = _ContactProxy()

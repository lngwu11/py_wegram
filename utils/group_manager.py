import json
import os
from typing import Dict, List, Any, Callable

from loguru import logger

import config
from admin.db import import_json_once, load_groups, remember_group_name, replace_groups, set_custom_name, upsert_groups
from api.wechat_api import wechat_api


class GroupMemberManager:
    """群成员管理器 - 支持多群组数据存储和查询"""

    def __init__(self, json_file_path: str = None):
        """
        初始化群成员管理器
        
        Args:
            json_file_path: JSON文件路径，如果不指定则使用默认路径
        """
        if json_file_path is None:
            # 使用用户指定的默认路径: 项目根目录/group.json
            self.json_file_path = config.runtime_path("group.json")
        else:
            self.json_file_path = json_file_path

        # 确保目录存在
        os.makedirs(os.path.dirname(self.json_file_path), exist_ok=True)

        # 加载现有数据
        self.data = self.load_from_json()

    def load_from_json(self) -> Dict[str, List[Dict[str, str]]]:
        """从数据库加载群成员。库为空时导入 group.json。"""
        try:
            import_json_once(self.json_file_path, None, replace_groups, lambda: not load_groups())
            data = load_groups()
            logger.info(f"群数据已从数据库加载，共 {len(data)} 个群")
            return data
        except Exception as e:
            logger.info(f"⚠️ 加载群数据失败: {e}")
            return {}

    def save_to_json(self, new_data: Dict[str, List[Dict[str, str]]] = None):
        """保存群成员到数据库。传入 new_data 时只更新这些群。"""
        try:
            if new_data is not None:
                self.data.update(new_data)
                upsert_groups(new_data)
            else:
                replace_groups(self.data)
            return True
        except Exception as e:
            logger.info(f"❌ 保存群数据失败: {e}")
            return False

    def extract_members(self, response: Dict[str, Any]) -> Dict[str, List[Dict[str, str]]]:
        """提取API响应（含成员头像 URL）"""
        data = response["Data"]
        chatroom_name = data.get("ChatroomUserName") or data.get("chatroomUserName") or ""
        new_data = data.get("NewChatroomData") or data.get("newChatroomData") or {}
        members_data = new_data.get("ChatRoomMember") or new_data.get("chatRoomMember") or []

        members = []
        for member in members_data or []:
            if not member:
                continue
            username = member.get("UserName") or member.get("userName") or ""
            nickname = member.get("NickName") or member.get("nickName") or ""
            displayname = member.get("DisplayName") or member.get("displayName") or ""
            avatar = (
                member.get("BigHeadImgUrl")
                or member.get("bigHeadImgUrl")
                or member.get("SmallHeadImgUrl")
                or member.get("smallHeadImgUrl")
                or ""
            )
            members.append({
                "username": username,
                "nickname": nickname,
                "displayname": displayname,
                "avatar": avatar,
            })

        return {chatroom_name: members}

    async def update_group_member(self, chatroom_id: str) -> bool:
        """
        使用微信API函数更新群组信息
        
        Args:
            wechat_api_func: 你的wechat_api函数
            chatroom_id: 群组ID
            
        Returns:
            bool: 更新是否成功
        """
        try:
            # 构建payload
            payload = {
                "QID": chatroom_id,
                "Wxid": config.WXID
            }
            group_member_response = await wechat_api("GROUP_MEMBER", payload)

            # 提取成员信息
            extracted_data = self.extract_members(group_member_response)

            if extracted_data:
                # 保存到JSON
                self.save_to_json(extracted_data)
                member_count = len(list(extracted_data.values())[0])
                logger.info(f"✅ 成功更新群 {chatroom_id}，共 {member_count} 名成员")
                return True
            else:
                logger.error(f"❌ 未能从响应中提取到成员信息")
                return False

        except Exception as e:
            logger.error(f"❌ 更新群组信息失败: {e}")
            return False

    async def delete_group(self, chatroom_id: str) -> bool:
        """
        删除指定群组的信息
        
        Args:
            chatroom_id: 要删除的群组ID
            
        Returns:
            bool: 删除是否成功
        """
        try:
            if chatroom_id in self.data:
                # 从内存中删除
                del self.data[chatroom_id]

                # 保存到JSON文件
                if self.save_to_json():
                    logger.info(f"✅ 成功删除群组 {chatroom_id}")
                    return True
                else:
                    logger.error(f"❌ 删除群组 {chatroom_id} 后保存文件失败")
                    return False
            else:
                logger.warning(f"⚠️ 群组 {chatroom_id} 不存在，无需删除")
                return False

        except Exception as e:
            logger.error(f"❌ 删除群组 {chatroom_id} 时发生错误: {e}")
            return False

    async def get_display_name(self, chatroom_id: str, username: str) -> str:
        """获取用户在指定群中的显示名称"""
        if chatroom_id not in self.data:
            payload = {
                "QID": chatroom_id,
                "Wxid": config.WXID
            }
            group_member_response = await wechat_api("GROUP_MEMBER", payload)

            new_data = self.extract_members(group_member_response)
            self.save_to_json(new_data)

        if chatroom_id in self.data:
            for member in self.data[chatroom_id]:
                if member["username"] == username:
                    return member["displayname"] if member["displayname"] else member["nickname"]

        return ""

    def get_all_members(self, chatroom_id: str) -> List[Dict[str, str]]:
        """获取指定群的所有成员"""
        return self.data.get(chatroom_id, [])

    def get_member_avatar(self, chatroom_id: str, username: str) -> str:
        """取某群内成员头像 URL（本地缓存的 GROUP_MEMBER 结果）。"""
        if not chatroom_id or not username:
            return ""
        for member in self.data.get(chatroom_id) or []:
            if member.get("username") == username:
                return (member.get("avatar") or "").strip()
        return ""

    def find_member_avatar(self, username: str) -> str:
        """跨群查找成员头像（取第一个非空）。"""
        if not username:
            return ""
        for members in self.data.values():
            for member in members:
                if member.get("username") == username:
                    avatar = (member.get("avatar") or "").strip()
                    if avatar:
                        return avatar
        return ""

    def search_user_across_groups(self, username: str) -> Dict[str, str]:
        """跨群查询用户，返回用户在各个群中的显示名"""
        result = {}

        for chatroom_id, members in self.data.items():
            for member in members:
                if member["username"] == username:
                    display_name = member["displayname"] if member["displayname"] else member["nickname"]
                    result[chatroom_id] = display_name
                    break

        return result

    async def sync_names(self) -> Dict[str, Any]:
        """从 wechat861 的群资料接口拉取群名和群备注。"""
        ids = list(self.data.keys())
        updated = 0
        failed = 0
        for start in range(0, len(ids), 20):
            batch = ids[start:start + 20]
            result = await wechat_api("GROUP_INFO", {
                "Wxid": config.WXID,
                "QID": ",".join(batch),
            }, timeout=8)
            contacts = []
            if isinstance(result, dict):
                data = result.get("Data") or {}
                if isinstance(data, dict):
                    contacts = data.get("ContactList") or data.get("contactList") or []
            if not contacts:
                failed += len(batch)
                continue
            by_id = {}
            for contact in contacts:
                if not isinstance(contact, dict):
                    continue
                username = _text(contact.get("UserName"))
                if username:
                    by_id[username] = contact
            for room_id in batch:
                contact = by_id.get(room_id)
                if not isinstance(contact, dict):
                    failed += 1
                    continue
                nickname = _text(contact.get("NickName"))
                remark = _text(contact.get("Remark"))
                if nickname:
                    remember_group_name(room_id, nickname)
                    updated += 1
                else:
                    failed += 1
                set_custom_name(room_id, remark)
        return {"ok": failed < len(ids), "updated": updated, "failed": failed, "total": len(ids)}

    def get_chatroom_list(self) -> List[str]:
        """获取所有群组ID列表"""
        return list(self.data.keys())

    def get_total_groups(self) -> int:
        """获取总群组数量"""
        return len(self.data)

    def get_total_members(self) -> int:
        """获取所有群组的总成员数（可能有重复用户）"""
        total = 0
        for members in self.data.values():
            total += len(members)
        return total

    def get_unique_users(self) -> set:
        """获取所有唯一用户的集合"""
        unique_users = set()
        for members in self.data.values():
            for member in members:
                unique_users.add(member["username"])
        return unique_users

    def batch_update_groups(self, wechat_api_func: Callable, chatroom_ids: List[str]) -> Dict[str, bool]:
        """
        批量更新多个群组
        
        Args:
            wechat_api_func: 你的wechat_api函数
            chatroom_ids: 群组ID列表
            
        Returns:
            Dict[str, bool]: 每个群组的更新结果
        """
        results = {}

        logger.info(f"🚀 开始批量更新 {len(chatroom_ids)} 个群组...")

        for i, chatroom_id in enumerate(chatroom_ids, 1):
            logger.info(f"\n[{i}/{len(chatroom_ids)}] 处理群组: {chatroom_id}")
            results[chatroom_id] = self.update_group_with_wechat_api(wechat_api_func, chatroom_id)

        # 统计结果
        success_count = sum(1 for success in results.values() if success)
        logger.info(f"\n📊 批量更新完成:")
        logger.info(f"   ✅ 成功: {success_count}")
        logger.info(f"   ❌ 失败: {len(chatroom_ids) - success_count}")

        return results


def _text(value) -> str:
    if isinstance(value, dict):
        return value.get("string") or value.get("String") or ""
    if isinstance(value, str):
        return value
    return ""


class _GroupProxy:
    def __getattr__(self, name):
        from admin.accounts import current
        return getattr(current().groups, name)


group_manager = _GroupProxy()

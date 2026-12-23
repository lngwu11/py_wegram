from typing import Optional

from loguru import logger

import config
from api.wechat_api import wechat_api

# 历史占位图：曾对 @openim 直接返回这张图，不算真实头像
_QYWX_PLACEHOLDER_MARKERS = ("qywx.jpg", "wechat2tg")


# 获取用户信息
class UserInfo:
    def __init__(self, name, avatar_url, remark="", nickname="", label_ids=""):
        self.name = name
        self.avatar_url = avatar_url
        self.remark = remark or ""
        self.nickname = nickname or ""
        self.label_ids = label_ids or ""


def is_placeholder_avatar(url: str) -> bool:
    text = (url or "").strip().lower()
    if not text:
        return True
    return any(m in text for m in _QYWX_PLACEHOLDER_MARKERS)


def _text_field(value) -> str:
    if isinstance(value, dict):
        return value.get("string") or value.get("String") or ""
    if isinstance(value, str):
        return value
    return ""


def _contact_fields(contact: dict, fallback: str = "") -> UserInfo:
    remark = _text_field(contact.get("Remark"))
    nickname = _text_field(contact.get("NickName"))
    label_ids = contact.get("LabelIDList") or contact.get("LabelIdList") or ""
    if isinstance(label_ids, list):
        label_ids = ",".join(str(x) for x in label_ids if str(x))
    else:
        label_ids = str(label_ids or "")
    name = remark or nickname or fallback
    avatar_url = (
        contact.get("BigHeadImgUrl")
        or contact.get("bigHeadImgUrl")
        or contact.get("SmallHeadImgUrl")
        or contact.get("smallHeadImgUrl")
        or ""
    )
    return UserInfo(name, avatar_url, remark=remark, nickname=nickname, label_ids=label_ids)


def _openim_fallback_name(wxid: str) -> str:
    if wxid.endswith("@openim"):
        return f"企微_{wxid[: -len('@openim')]}"
    return f"企微_{wxid}"


async def _search_openim_contact(wxid: str) -> Optional[UserInfo]:
    """企微：SearchQWContact 拿昵称/头像。"""
    try:
        result = await wechat_api("WECOM_SEARCH", {
            "Wxid": config.WXID,
            "Username": wxid,
        })
    except Exception as e:
        logger.warning(f"企微搜索失败 wxid={wxid}: {e}")
        return None
    if not isinstance(result, dict) or not result.get("Success"):
        return None
    data = result.get("Data") or {}
    info = data.get("info") or data.get("Info") or {}
    if not isinstance(info, dict) or not info:
        return None
    nickname = _text_field(
        info.get("Nickname")
        or info.get("nickname")
        or info.get("NickName")
        or info.get("Remark")
        or info.get("remark")
        or ""
    )
    avatar = (
        info.get("Highpxpic")
        or info.get("highpxpic")
        or info.get("Pic")
        or info.get("pic")
        or info.get("BigHeadimg")
        or info.get("bigHeadimg")
        or info.get("SmallHeadimg")
        or info.get("smallHeadimg")
        or ""
    )
    name = nickname or _openim_fallback_name(wxid)
    if not avatar and not nickname:
        return None
    return UserInfo(name, avatar, nickname=nickname or name)


async def _get_contract_detail(towxids_str: str, chatroom: str = ""):
    body = {
        "Wxid": config.WXID,
        "ChatRoom": chatroom or "",
        "Towxids": towxids_str,
    }
    result = await wechat_api("USER_INFO", body)
    if not isinstance(result, dict) or not result.get("Success"):
        error_msg = result.get("Message", "未知错误") if isinstance(result, dict) else "wechat861 无响应"
        logger.error(f"API请求失败: {error_msg}")
        return None
    data = result.get("Data") or {}
    return data.get("ContactList") or data.get("contactList") or []


async def get_user_info(towxids, chatroom: str = ""):
    """查联系人资料。chatroom 有助于群内 @openim 成员出头像。"""
    # 处理输入参数：如果是列表则用逗号连接，如果是字符串则直接使用
    if isinstance(towxids, list):
        if not towxids:  # 空列表检查
            return {}
        wxid_list = towxids
        towxids_str = ','.join(towxids)
        is_batch = True
    else:
        wxid_list = [towxids]
        towxids_str = towxids
        is_batch = False

    contact_list = await _get_contract_detail(towxids_str, chatroom)
    if contact_list is None:
        if is_batch:
            # 批量失败时，对企微逐个兜底搜索
            out = {}
            for wxid in wxid_list:
                if str(wxid).endswith("@openim"):
                    out[wxid] = await _search_openim_contact(wxid)
                else:
                    out[wxid] = None
            return out
        if str(towxids_str).endswith("@openim"):
            return await _search_openim_contact(towxids_str)
        return None

    try:
        if is_batch:
            user_info_dict = {}
            for i, wxid in enumerate(wxid_list):
                info = None
                if i < len(contact_list) and isinstance(contact_list[i], dict):
                    fallback = _openim_fallback_name(wxid) if str(wxid).endswith("@openim") else f"微信_{wxid}"
                    info = _contact_fields(contact_list[i], fallback)
                    # GetContact 对企微常空头像/空昵称：再用 SearchQWContact
                    if str(wxid).endswith("@openim") and (
                        is_placeholder_avatar(info.avatar_url) or str(info.name).startswith("企微_")
                    ):
                        searched = await _search_openim_contact(wxid)
                        if searched:
                            if searched.avatar_url:
                                info.avatar_url = searched.avatar_url
                            if searched.name and not str(info.name).startswith("企微_"):
                                pass
                            elif searched.name:
                                info.name = searched.name
                                info.nickname = searched.nickname or info.nickname
                elif str(wxid).endswith("@openim"):
                    info = await _search_openim_contact(wxid)
                user_info_dict[wxid] = info
            return user_info_dict

        if contact_list and isinstance(contact_list[0], dict):
            fallback = (
                _openim_fallback_name(towxids_str)
                if str(towxids_str).endswith("@openim")
                else towxids_str
            )
            info = _contact_fields(contact_list[0], fallback)
            if str(towxids_str).endswith("@openim") and (
                is_placeholder_avatar(info.avatar_url) or str(info.name).startswith("企微_")
            ):
                searched = await _search_openim_contact(towxids_str)
                if searched:
                    if searched.avatar_url:
                        info.avatar_url = searched.avatar_url
                    if searched.name:
                        info.name = searched.name
                        info.nickname = searched.nickname or info.nickname
            return info

        if str(towxids_str).endswith("@openim"):
            return await _search_openim_contact(towxids_str)
    except (KeyError, IndexError, TypeError) as e:
        logger.error(f"解析联系人信息时出错: {str(e)}")

    if is_batch:
        return {wxid: None for wxid in wxid_list}
    if str(towxids_str).endswith("@openim"):
        return await _search_openim_contact(towxids_str)
    return None


# 修改后的函数
async def get_friends():
    """
    获取所有好友联系人并分类
    
    Returns:
        tuple: (friend_contacts, gh_contacts, chatroom_contacts)
            - friend_contacts: 私聊联系人ID列表（个人用户）
            - gh_contacts: 以gh_开头的联系人ID列表（公众号）
            - chatroom_contacts: 以@chatroom结尾的联系人ID列表（群聊）
    """

    # 初始化变量
    current_wx_seq = 0
    current_chatroom_seq = 0
    continue_flag = 1

    # 存储所有联系人
    all_contacts = []
    page_count = 0

    # 循环获取直到没有更多数据
    while continue_flag == 1:
        page_count += 1
        logger.debug(f"正在获取第 {page_count} 页数据...")

        # 构建请求体
        body = {
            "CurrentChatRoomContactSeq": current_chatroom_seq,
            "CurrentWxcontactSeq": current_wx_seq,
            "Wxid": config.WXID
        }

        try:
            # 调用API
            response = await wechat_api("USER_LIST", body)
            if not isinstance(response, dict) or not response.get("Success", False):
                error_msg = response.get("Message", "未知错误") if isinstance(response, dict) else "wechat861 无响应"
                logger.info(f"API调用失败: {error_msg}")
                break

            # 获取数据
            data = response.get('Data', {})

            # 更新分页参数
            continue_flag = data.get('CountinueFlag', 0)
            current_wx_seq = data.get('CurrentWxcontactSeq', 0)
            current_chatroom_seq = data.get('CurrentChatRoomContactSeq', 0)

            # 获取当前页的联系人列表
            contact_list = data.get('ContactUsernameList', [])
            contact_count = len(contact_list)

            logger.debug(f"第 {page_count} 页获取到 {contact_count} 个联系人")

            # 添加到总列表
            all_contacts.extend(contact_list)

            # 如果没有更多数据，退出循环
            if continue_flag == 0:
                logger.debug("已获取所有联系人数据")
                break

        except Exception as e:
            logger.error(f"请求第 {page_count} 页时发生错误: {str(e)}")
            break

    # 分类联系人
    gh_contacts = []  # 公众号（以gh_开头）
    chatroom_contacts = []  # 群聊（以@chatroom结尾）
    friend_contacts = []  # 私聊联系人（其余）

    for contact in all_contacts:
        if contact.startswith('gh_'):
            gh_contacts.append(contact)
        elif contact.endswith('@chatroom'):
            chatroom_contacts.append(contact)
        else:
            friend_contacts.append(contact)

    # 统计信息
    total_count = len(all_contacts)
    gh_count = len(gh_contacts)
    chatroom_count = len(chatroom_contacts)
    friend_count = len(friend_contacts)

    logger.debug("=" * 50)
    logger.debug("获取完成！")
    logger.debug(f"总页数: {page_count}")
    logger.debug(f"总联系人数: {total_count}")
    logger.debug(f"🏢 公众号数量 (gh_开头): {gh_count}")
    logger.debug(f"👥 群聊数量 (@chatroom结尾): {chatroom_count}")
    logger.debug(f"👤 私聊联系人数量: {friend_count}")
    logger.debug("=" * 50)

    return friend_contacts, chatroom_contacts, gh_contacts

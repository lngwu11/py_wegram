import asyncio
from typing import Any, Dict, Optional, Union

import aiohttp
import requests
from loguru import logger

import config


class WeChatAPIPaths:
    """微信API路径配置"""

    # 登录
    GET_PROFILE = "/User/GetContractProfile"
    AUTO_HEART_BEAT = "/Login/AutoHeartBeat"
    AUTO_HEART_BEAT_LOG = "/Login/AutoHeartBeatLog"
    HEART_BEAT_SILENT = "/Login/HeartBeatSilent"
    CLOSE_AUTO_HEART_BEAT = "/Login/CloseAutoHeartBeat"
    TWICE_LOGIN = "/Login/LoginTwiceAutoAuth"
    LOGIN_GET_QR = "/Login/LoginGetQR"
    LOGIN_CHECK_QR = "/Login/LoginCheckQR"
    LOGIN_VERIFY_CODE = "/Login/YPayVerificationcode"

    # 消息
    SEND_TEXT = "/Msg/SendTxt"
    SEND_IMAGE = "/Msg/UploadImg"
    SEND_VIDEO = "/Msg/SendVideo"
    SEND_EMOJI = "/Msg/SendEmoji"
    SEND_VOICE = "/Msg/SendVoice"
    SEND_APP = "/Msg/SendApp"
    SEND_LOCATION = "/Msg/ShareLocation"
    REVOKE = "/Msg/Revoke"
    UPLOAD_FILE = "/Tools/UploadAppAttachApi"

    # 联系人
    USER_INFO = "/Friend/GetContractDetail"
    USER_LIST = "/Friend/GetContractList"
    USER_PASS = "/Friend/PassVerify"
    USER_SEARCH = "/Friend/Search"
    USER_ADD = "/Friend/SendRequest"
    USER_REMARK = "/Friend/SetRemarks"
    WECOM_ADD = "/QWContact/QWAddContact"
    WECOM_APPLY = "/QWContact/QWApplyAddContact"
    WECOM_SEARCH = "/QWContact/SearchQWContact"

    # 群聊
    GROUP_QUIT = "/Group/Quit"
    GROUP_INFO = "/Group/GetChatRoomInfo"
    GROUP_INFO_DETAIL = "/Group/GetChatRoomInfoDetail"
    GROUP_REMARK = "/Group/SetChatRoomRemarks"
    GROUP_MEMBER = "/Group/GetChatRoomMemberDetail"
    GROUP_SET_NAME = "/Group/SetChatRoomName"
    GROUP_SET_ANNOUNCEMENT = "/Group/SetChatRoomAnnouncement"
    GROUP_INVITE = "/Group/InviteChatRoomMember"
    GROUP_DEL_MEMBER = "/Group/DelChatRoomMember"

    # 标签
    LABEL_LIST = "/Label/GetList"
    LABEL_ADD = "/Label/Add"
    LABEL_UPDATE_LIST = "/Label/UpdateList"
    LABEL_DELETE = "/Label/Delete"

    # 初始化同步
    NEW_INIT = "/Login/Newinit"

    # 工具
    GET_IMAGE_CDN = "/Tools/CdnDownloadImage"
    GET_IMAGE = "/Tools/DownloadImg"
    GET_VIDEO = "/Tools/DownloadVideo"
    GET_FILE = "/Tools/DownloadFile"
    GET_VOICE = "/Tools/DownloadVoice"

    # 支付
    AUTO_HONGBAO = "/TenPay/AutoHongBao"
    GET_ENCRYPT_INFO = "/TenPay/GetEncryptInfo"
    RECEIVE_WXHB = "/TenPay/Receivewxhb"
    QRYDETAIL_WXHB = "/TenPay/Qrydetailwxhb"
    OPEN_WXHB = "/TenPay/Openwxhb"

    @classmethod
    def get_path(cls, name: str) -> Optional[str]:
        """根据名称获取路径"""
        # 统一转换为大写
        attr_name = name.upper()
        path = getattr(cls, attr_name, None)

        if path is None:
            available_paths = cls.list_paths()
            logger.warning(f"未找到API路径 '{name}'，可用路径: {available_paths}")

        return path

    @classmethod
    def list_paths(cls) -> list:
        """列出所有可用的路径名称"""
        return [attr for attr in dir(cls)
                if not attr.startswith('_')
                and not callable(getattr(cls, attr))
                and isinstance(getattr(cls, attr), str)]

    @classmethod
    def get_path_mapping(cls) -> Dict[str, str]:
        """获取所有路径映射"""
        return {attr.lower(): getattr(cls, attr)
                for attr in cls.list_paths()}


def _resolve_api_path(api_path: str) -> Optional[str]:
    """解析API路径"""
    if api_path.startswith('/'):
        # 已经是完整路径
        return api_path
    else:
        # 需要从配置中获取路径
        resolved_path = WeChatAPIPaths.get_path(api_path)
        if resolved_path is None:
            available = WeChatAPIPaths.list_paths()
            logger.error(f"无效的API路径名称: '{api_path}'，可用名称: {[p.lower() for p in available]}")
        return resolved_path


async def wechat_api(
        api_path: str,
        body: Optional[Dict[str, Any]] = None,
        query_params: Optional[Dict[str, Any]] = None,
        timeout: int = 30
) -> Union[Dict[str, Any], bool]:
    """
    异步微信API调用函数
    
    Args:
        api_path: API路径或路径名称（如 'get_profile' 或 '/User/GetContractProfile'）
        body: 请求体数据
        query_params: URL查询参数
        timeout: 超时时间（秒）
    
    Returns:
        成功时返回响应JSON，失败时返回False
    """
    # 解析API路径
    resolved_path = _resolve_api_path(api_path)
    if resolved_path is None:
        return False

    api_url = f"{config.BASE_URL}{resolved_path}"

    try:
        # 设置超时时间
        client_timeout = aiohttp.ClientTimeout(total=timeout)

        async with aiohttp.ClientSession(timeout=client_timeout) as session:
            async with session.post(
                    url=api_url,
                    json=body,
                    params=query_params
            ) as response:
                if response.status == 200:
                    return await response.json()
                else:
                    response_text = await response.text()
                    logger.error(f"API调用失败 [{api_path}]，状态码: {response.status}, 响应: {response_text}")
                    return False

    except asyncio.TimeoutError:
        logger.error(f"API调用超时 [{api_path}]: {api_url}")
        return False
    except aiohttp.ClientError as e:
        logger.error(f"HTTP客户端错误 [{api_path}]: {e}")
        return False
    except Exception as e:
        logger.error(f"调用微信API时出错 [{api_path}]: {e}")
        return False


def wechat_api_sync(
        api_path: str,
        body: Optional[Dict[str, Any]] = None,
        query_params: Optional[Dict[str, Any]] = None,
        timeout: int = 30
) -> Union[Dict[str, Any], bool]:
    """
    同步微信API调用函数
    
    Args:
        api_path: API路径或路径名称
        body: 请求体数据
        query_params: URL查询参数
        timeout: 超时时间（秒）
    
    Returns:
        成功时返回响应JSON，失败时返回False
    """
    # 解析API路径
    resolved_path = _resolve_api_path(api_path)
    if resolved_path is None:
        return False

    api_url = f"{config.BASE_URL}{resolved_path}"

    try:
        response = requests.post(
            url=api_url,
            json=body,
            params=query_params,
            timeout=timeout
        )

        if response.status_code == 200:
            return response.json()
        else:
            logger.error(f"API调用失败 [{api_path}]，状态码: {response.status_code}, 响应: {response.text}")
            return False

    except requests.exceptions.Timeout:
        logger.error(f"API调用超时 [{api_path}]: {api_url}")
        return False
    except requests.exceptions.RequestException as e:
        logger.error(f"HTTP请求错误 [{api_path}]: {e}")
        return False
    except Exception as e:
        logger.error(f"调用微信API时出错 [{api_path}]: {e}")
        return False


async def _send_telegram_text(to_wxid: str, text: str) -> bool:
    """发送文本消息到微信"""
    payload = {
        "At": "",
        "Content": text,
        "ToWxid": to_wxid,
        "Type": 1,
        "Wxid": config.MY_WXID
    }
    return await wechat_api("SEND_TEXT", payload)

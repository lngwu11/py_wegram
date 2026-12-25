import base64
import datetime
import io
import math
import os
from typing import Tuple

from loguru import logger

import config
from api.wechat_api import wechat_api


def _as_int(value, default=0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def dated_media_dir(base: str, create_time=None) -> str:
    """chat_images|chat_videos 下按 YYYY-MM-DD 归类。"""
    try:
        ts = int(create_time) if create_time else 0
        day = (
            datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
            if ts > 0
            else datetime.datetime.now().strftime("%Y-%m-%d")
        )
    except (TypeError, ValueError, OSError):
        day = datetime.datetime.now().strftime("%Y-%m-%d")
    return os.path.join(base, day)


def image_magic_ok(data: bytes) -> bool:
    if not data or len(data) < 24:
        return False
    if data.startswith(b"\xff\xd8"):
        return True
    if data.startswith(b"\x89PNG"):
        return True
    if data.startswith(b"GIF8"):
        return True
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    if data.startswith(b"BM"):
        return True
    return False


def image_end_ok(data: bytes) -> bool:
    if not data:
        return False
    tail = data[-64:]
    if data.startswith(b"\xff\xd8"):
        return b"\xff\xd9" in tail
    if data.startswith(b"\x89PNG"):
        return b"IEND" in data[-16:]
    if data.startswith(b"GIF8"):
        return data.rstrip(b"\x00").endswith(b";")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return True
    return image_magic_ok(data)


def image_bytes_complete(data: bytes, expected: int = 0, thumb: int = 0) -> bool:
    """完整聊天图：能识别格式、结尾完整，且体积接近原图而不是缩略图。"""
    if not image_magic_ok(data) or not image_end_ok(data):
        return False
    size = len(data)
    if expected > 0 and size < int(expected * 0.9):
        return False
    if thumb > 0 and expected > int(thumb * 1.5) and size <= int(thumb * 1.2):
        return False
    return True


def image_file_complete(path: str, expected: int = 0, thumb: int = 0) -> bool:
    if not path or not os.path.isfile(path):
        return False
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:
        return False
    return image_bytes_complete(data, expected, thumb)


def img_sizes(file_info: dict) -> Tuple[int, int]:
    info = file_info if isinstance(file_info, dict) else {}
    expected = _as_int(info.get("length") or info.get("hdlength"))
    thumb = _as_int(info.get("cdnthumblength"))
    return expected, thumb


def _write_atomic(path: str, data: bytes) -> None:
    tmp = path + ".tmp"
    with open(tmp, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


async def get_image(msg_id: str, from_wxid: str, data_json, create_time=None) -> Tuple[bool, str, str]:
    return await chunked_download(
        api_path="GET_IMAGE",
        msg_id=msg_id,
        from_wxid=from_wxid,
        data_json=data_json,
        file_key="img",
        file_extension="png",
        save_dir=dated_media_dir(config.runtime_path("chat_images"), create_time),
    )


async def get_video(msg_id: str, from_wxid: str, data_json, create_time=None) -> Tuple[bool, str, str]:
    from config import cfg
    return await chunked_download(
        api_path="GET_VIDEO",
        msg_id=msg_id,
        from_wxid=from_wxid,
        data_json=data_json,
        file_key="videomsg",
        file_extension="mp4",
        save_dir=dated_media_dir(config.runtime_path("chat_videos"), create_time),
        max_bytes=cfg.media.max_video_bytes,
    )


async def get_file(msg_id: str, from_wxid: str, data_json) -> Tuple[bool, str, str]:
    return await chunked_download(
        api_path="GET_FILE",
        msg_id=msg_id,
        from_wxid=from_wxid,
        data_json=data_json,
        file_key="appmsg",
        file_extension="",
        save_dir=config.runtime_path("chat_files")
    )


# 分段下载函数
async def chunked_download(api_path: str, msg_id: str, from_wxid: str, data_json: dict, file_key: str, file_extension: str, save_dir: str = None, max_bytes: int = None) -> Tuple[bool, str, str]:
    try:
        # 提取文件信息
        file_info = data_json["msg"][file_key]
        md5 = file_info.get("md5")
        if not md5:
            # 生成 8位日期 + 6位时间 的替代值
            now = datetime.datetime.now()
            md5 = now.strftime("%Y%m%d%H%M%S")
        data_length = int(file_info.get("length") or file_info.get("appattach").get("totallen"))
        if max_bytes and data_length > max_bytes:
            logger.warning(f"跳过下载，大小 {data_length} 超过限制 {max_bytes}")
            return False, f"超过大小限制 {data_length}>{max_bytes}", ""
        file_title = (file_info.get("title") or "")
        expected, thumb = img_sizes(file_info) if file_key == "img" else (data_length, 0)

        # 文件名和路径
        if not file_title:
            filename = f"{md5}.{file_extension}"
        else:
            filename = f"{file_title}"

        filepath = ""
        if save_dir:
            filepath = os.path.join(save_dir, filename)

            # 已有完整文件才复用；缩略图或半截文件重新下载
            if os.path.exists(filepath):
                if file_key != "img" or image_file_complete(filepath, expected, thumb):
                    if file_key != "img" or os.path.getsize(filepath) > 0:
                        return True, filepath, filename
                try:
                    os.remove(filepath)
                except OSError:
                    pass

            # 确保保存目录存在
            os.makedirs(save_dir, exist_ok=True)

        # 用于存储所有分段的二进制数据
        all_binary_data = bytearray()
        cdn_success = False

        # 优先使用cdn下载（仅对图片）
        if file_key == "img":
            try:
                aeskey = data_json["msg"]["img"]["aeskey"]
                # 按优先级顺序获取第一个非空的CDN URL
                cdnurl = (data_json["msg"]["img"].get("cdnbigimgurl") or
                          data_json["msg"]["img"].get("cdnmidimgurl") or
                          data_json["msg"]["img"].get("cdnthumburl") or
                          "")

                if cdnurl:
                    cdn_body = {
                        "FileAesKey": aeskey,
                        "FileNo": cdnurl,
                        "Wxid": config.WXID
                    }
                    response_data = await wechat_api("GET_IMAGE_CDN", cdn_body)

                    cdn_base64 = ""
                    # 检查响应数据结构
                    if (response_data and "Data" in response_data and "Image" in response_data["Data"]):
                        cdn_base64 = response_data["Data"]["Image"] or ""

                    if cdn_base64:
                        # 移除可能的base64头部
                        if ',' in cdn_base64:
                            cdn_base64 = cdn_base64.split(',', 1)[1]
                        # 解码base64为二进制数据
                        cdn_binary_data = base64.b64decode(cdn_base64)
                        if max_bytes and len(cdn_binary_data) > max_bytes:
                            logger.warning(f"跳过下载，CDN 数据 {len(cdn_binary_data)} 超过限制 {max_bytes}")
                            return False, f"超过大小限制 {len(cdn_binary_data)}>{max_bytes}", ""
                        # 线上常见 cdnbigimgurl 实际就是缩略图号，体积不够时改走原图下载
                        if image_bytes_complete(cdn_binary_data, expected, thumb):
                            all_binary_data.extend(cdn_binary_data)
                            cdn_success = True
                        else:
                            logger.warning(
                                f"CDN 图片不完整 msg_id={msg_id} got={len(cdn_binary_data)} "
                                f"expected={expected} thumb={thumb}"
                            )
            except Exception as e:
                logger.warning(f"CDN 下载失败 msg_id={msg_id}: {e}")
                cdn_success = False

        # 如果CDN下载失败或不是图片，使用分段下载
        if not cdn_success:
            # 配置分段大小
            chunk_size = 256 * 256
            total_chunks = math.ceil(data_length / chunk_size) if data_length else 1

            # 初始化分段参数
            chunk_index = 1
            next_start_pos = 0
            next_chunk_size = min(chunk_size, data_length) if data_length else chunk_size

            # 循环下载所有分段
            retry_attempted = False  # 添加重试标志
            while True:
                logger.debug(f"下载分段 {chunk_index}/{total_chunks}, 起始位置: {next_start_pos}, 大小: {next_chunk_size}")

                # 构建请求参数
                if file_key == "appmsg":
                    payload = {
                        "AppID": file_info["appid"],
                        "AttachId": file_info["appattach"]["attachid"],
                        "DataLen": data_length,
                        "Section": {
                            "DataLen": next_chunk_size,
                            "StartPos": next_start_pos
                        },
                        "UserName": "",
                        "Wxid": config.WXID
                    }
                else:
                    payload = {
                        "CompressType": 0,
                        "DataLen": _as_int(data_length),
                        "MsgId": _as_int(msg_id),
                        "Section": {
                            "DataLen": _as_int(next_chunk_size),
                            "StartPos": _as_int(next_start_pos)
                        },
                        "Wxid": config.WXID,
                        "ToWxid": from_wxid
                    }

                # 发送请求
                response_data = await wechat_api(api_path, payload)
                binary_chunk = b""

                # 解析响应JSON
                try:
                    if not isinstance(response_data, dict):
                        logger.error("下载接口无响应")
                        return False, "下载接口无响应", ""
                    if 'Data' in response_data and 'data' in response_data['Data'] and 'buffer' in response_data['Data']['data']:
                        # 获取base64字符串
                        base64_data = response_data['Data']['data']['buffer']

                        # 移除可能存在的base64头部
                        if ',' in base64_data:
                            base64_data = base64_data.split(',', 1)[1]

                        # 解码base64为二进制
                        binary_chunk = base64.b64decode(base64_data)
                        if not binary_chunk:
                            logger.error(f"分段为空 msg_id={msg_id} start={next_start_pos}")
                            return False, "分段为空", ""

                        # 添加到总数据中
                        if max_bytes and len(all_binary_data) + len(binary_chunk) > max_bytes:
                            logger.warning(f"下载中止，已超过限制 {max_bytes}")
                            return False, f"超过大小限制 {max_bytes}", ""
                        all_binary_data.extend(binary_chunk)
                        logger.debug(f"成功接收分段 {chunk_index}, 大小: {len(binary_chunk)} 字节")
                    else:
                        # 当第一次请求获取不到buffer时，尝试更改payload重新请求
                        if chunk_index == 1 and not retry_attempted:
                            retry_attempted = True  # 标记已尝试重试
                            logger.warning("第一次请求未获取到buffer，尝试更改请求参数...")

                            # 临时更改payload
                            if file_key == "appmsg":
                                temp_payload = {
                                    "AppID": file_info["appid"],
                                    "AttachId": file_info["appattach"]["attachid"],
                                    "Section": {
                                        "DataLen": chunk_size,
                                        "StartPos": 0
                                    },
                                    "UserName": "",
                                    "Wxid": config.WXID
                                }
                            else:
                                temp_payload = {
                                    "CompressType": 0,
                                    "MsgId": _as_int(msg_id),
                                    "Section": {
                                        "DataLen": _as_int(chunk_size),
                                        "StartPos": 0
                                    },
                                    "Wxid": config.WXID,
                                    "ToWxid": from_wxid
                                }

                            # 发送临时请求
                            temp_data = await wechat_api(api_path, temp_payload)

                            # 尝试获取totalLen
                            if isinstance(temp_data, dict) and 'Data' in temp_data and 'totalLen' in temp_data['Data']:
                                # 更新data_length
                                new_data_length = temp_data['Data']['totalLen']

                                # 使用新的data_length重新计算参数
                                data_length = new_data_length
                                total_chunks = math.ceil(data_length / chunk_size) if data_length else 1
                                next_chunk_size = min(chunk_size, data_length) if data_length else chunk_size

                                # 重新开始下载
                                continue
                            else:
                                logger.error("临时请求未能获取到totalLen，终止下载")
                                return False, "临时请求未能获取到totalLen", ""
                        else:
                            if chunk_index == 1:
                                logger.error("重试后仍无法获取buffer，终止下载")
                                return False, "重试后仍无法获取buffer", ""
                            else:
                                logger.error(f"响应格式错误: 找不到Data.data.buffer字段")
                                return False, f"响应格式错误: 找不到Data.data.buffer字段", ""
                except Exception as e:
                    logger.error(f"处理响应数据时出错: {str(e)}")
                    return False, f"处理响应数据时出错: {str(e)}", ""

                # 按实际收到的字节推进，避免短分段被当成下完
                next_start_pos = len(all_binary_data)
                if file_key == "img" and image_bytes_complete(bytes(all_binary_data), expected, thumb):
                    break
                if data_length and next_start_pos >= data_length:
                    break
                if not data_length and len(binary_chunk) < next_chunk_size:
                    break
                remaining_data = (data_length - next_start_pos) if data_length else chunk_size
                if remaining_data <= 0:
                    break
                chunk_index += 1
                next_chunk_size = min(chunk_size, remaining_data)
                total_chunks = max(total_chunks, chunk_index)

        payload_bytes = bytes(all_binary_data)
        if file_key == "img" and not image_bytes_complete(payload_bytes, expected, thumb):
            logger.warning(
                f"图片下载不完整 msg_id={msg_id} got={len(payload_bytes)} expected={expected} thumb={thumb}"
            )
            return False, "图片下载不完整", ""

        if save_dir:
            # 将完整的二进制数据写入文件
            _write_atomic(filepath, payload_bytes)
            return True, filepath, filename
        else:
            # 转换为 BytesIO（推荐）
            file_buffer = io.BytesIO(payload_bytes)
            return True, file_buffer, filename

    except Exception as e:
        logger.exception(f"下载失败: {str(e)}")
        return False, f"下载失败: {str(e)}", ""

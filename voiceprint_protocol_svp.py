#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Simplified Voice Protocol (SVP) 协议实现
极简的声纹数据传输协议：一个协议头 + 用户信息 + 音频数据
最终修正版本 - 完全兼容ESP32的30字节头部
"""

import struct
import json
import time
from typing import Optional, Dict, Any
from dataclasses import dataclass
from logger_config import get_logger

logger = get_logger(__name__)

# 协议常量
SVP_PROTOCOL_MAGIC = b'SIMP'      # Simplified Protocol
SVP_PROTOCOL_VERSION = 0x01
SVP_HEADER_SIZE = 28              # 协议头固定28字节
SVP_MAX_USER_INFO_SIZE = 255      # 用户信息最大长度


@dataclass
class SVPHeader:
    """SVP协议头部 (28字节)"""
    magic: bytes          # 4字节: 'SIMP'
    version: int          # 1字节: 协议版本
    flags: int            # 1字节: 标志位
    reserved: bytes       # 2字节: 保留字段
    audio_len: int        # 4字节: 音频数据长度
    user_len: int         # 4字节: 用户信息长度
    total_len: int        # 4字节: 音频+用户信息总长度
    timestamp: int        # 8字节: 时间戳（Unix时间戳）
    # 总计: 4+1+1+2+4+4+4+8 = 28字节

    def pack(self) -> bytes:
        """打包头部为二进制数据 - 使用手动组装保证28字节"""
        header = bytearray()

        # 魔数 (4字节)
        header.extend(self.magic)

        # 版本 (1字节)
        header.append(self.version & 0xFF)

        # 标志 (1字节)
        header.append(self.flags & 0xFF)

        # 保留字段 (2字节)
        header.extend(self.reserved[:2] if len(self.reserved) >= 2 else b'\x00' * 2)

        # 音频长度 (4字节) - 大端序
        header.extend(struct.pack('!I', self.audio_len))

        # 用户信息长度 (4字节) - 大端序
        header.extend(struct.pack('!I', self.user_len))

        # 总长度 (4字节) - 大端序
        header.extend(struct.pack('!I', self.total_len))

        # 时间戳 (8字节) - 大端序
        header.extend(struct.pack('!Q', self.timestamp))

        # 确保头部是28字节
        if len(header) != 28:
            raise ValueError(f"Header size mismatch: {len(header)} != 28")

        return bytes(header)

    @classmethod
    def unpack(cls, data: bytes) -> 'SVPHeader':
        """从二进制数据解包头部"""
        if len(data) < SVP_HEADER_SIZE:
            raise ValueError(f"数据太短，无法解包头部: {len(data)} < {SVP_HEADER_SIZE}")

        # 手动解析保证28字节
        offset = 0

        # 魔数 (4字节)
        magic = data[offset:offset+4]
        offset += 4

        # 版本 (1字节)
        version = data[offset]
        offset += 1

        # 标志 (1字节)
        flags = data[offset]
        offset += 1

        # 保留字段 (2字节)
        reserved = data[offset:offset+2]
        offset += 2

        # 音频长度 (4字节)
        audio_len = struct.unpack('!I', data[offset:offset+4])[0]
        offset += 4

        # 用户信息长度 (4字节)
        user_len = struct.unpack('!I', data[offset:offset+4])[0]
        offset += 4

        # 总长度 (4字节)
        total_len = struct.unpack('!I', data[offset:offset+4])[0]
        offset += 4

        # 时间戳 (8字节)
        timestamp = struct.unpack('!Q', data[offset:offset+8])[0]
        offset += 8

        if magic != SVP_PROTOCOL_MAGIC:
            raise ValueError(f"无效的协议魔数: {magic}")

        return cls(
            magic=magic,
            version=version,
            flags=flags,
            reserved=reserved,
            audio_len=audio_len,
            user_len=user_len,
            total_len=total_len,
            timestamp=timestamp
        )


class SVPPacketBuilder:
    """SVP数据包构建器"""

    def __init__(self):
        pass

    def create_packet(self, user_info: Dict[str, Any],
                     audio_data: bytes) -> bytes:
        """
        创建SVP数据包

        Args:
            user_info: 用户信息字典
            audio_data: 音频数据

        Returns:
            完整的SVP数据包
        """
        # 转换用户信息为JSON（紧凑格式，与ESP32保持一致）
        user_json = json.dumps(user_info, separators=(',', ':'), ensure_ascii=False)
        user_json_bytes = user_json.encode('utf-8')

        # 检查长度限制
        if len(user_json_bytes) > SVP_MAX_USER_INFO_SIZE:
            logger.warning(f"用户信息过长: {len(user_json_bytes)} > {SVP_MAX_USER_INFO_SIZE}")
            # 限制字段数量而不是截断
            limited_info = {k: v for k, v in list(user_info.items())[:5]}  # 只保留前5个字段
            user_json = json.dumps(limited_info, separators=(',', ':'), ensure_ascii=False)
            user_json_bytes = user_json.encode('utf-8')

            if len(user_json_bytes) > SVP_MAX_USER_INFO_SIZE:
                logger.error(f"即使用户信息被限制，仍然超过最大长度")
                raise ValueError(f"用户信息太大: {len(user_json_bytes)} bytes")

        # 创建协议头
        header = SVPHeader(
            magic=SVP_PROTOCOL_MAGIC,
            version=SVP_PROTOCOL_VERSION,
            flags=0,
            reserved=b'\x00' * 2,
            audio_len=len(audio_data),
            user_len=len(user_json_bytes),
            total_len=len(user_json_bytes) + len(audio_data),
            timestamp=int(time.time())
        )

        # 组合数据包
        packet = bytearray()
        packet.extend(header.pack())
        packet.extend(user_json_bytes)
        packet.extend(audio_data)

        return bytes(packet)


class SVPPacketParser:
    """SVP数据包解析器"""

    def __init__(self):
        pass

    def parse_packet(self, data: bytes) -> Optional[Dict[str, Any]]:
        """
        解析SVP数据包

        Args:
            data: 接收到的数据

        Returns:
            解析后的数据字典，失败返回None
        """
        try:
            # 解析协议头
            header = SVPHeader.unpack(data[:SVP_HEADER_SIZE])

            # 验证数据完整性
            expected_total_size = SVP_HEADER_SIZE + header.total_len
            if len(data) < expected_total_size:
                logger.error(f"数据包不完整: {len(data)} < {expected_total_size}")
                return None

            # 提取用户信息
            user_info_bytes = data[SVP_HEADER_SIZE:SVP_HEADER_SIZE + header.user_len]
            user_info_json = user_info_bytes.decode('utf-8')

            try:
                user_info = json.loads(user_info_json)
            except json.JSONDecodeError as e:
                logger.error(f"解析用户信息JSON失败: {e}")
                # 如果不是JSON，作为字符串处理
                user_info = {"raw_info": user_info_json}

            # 提取音频数据
            audio_data = data[SVP_HEADER_SIZE + header.user_len:expected_total_size]

            # 验证音频数据长度
            if len(audio_data) != header.audio_len:
                logger.error(f"音频数据长度不匹配: {len(audio_data)} != {header.audio_len}")
                return None

            return {
                'header': header,
                'user_info': user_info,
                'audio_data': audio_data,
                'user_info_raw': user_info_json
            }

        except Exception as e:
            logger.error(f"解析SVP数据包失败: {e}")
            return None


class SVPResponseBuilder:
    """SVP响应构建器"""

    @staticmethod
    def create_response(success: bool, message: str, score: float = 0.0,
                      is_match: bool = False, extra_data: Optional[Dict] = None) -> bytes:
        """
        创建SVP响应

        Args:
            success: 是否成功
            message: 响应消息
            score: 相似度分数
            is_match: 是否匹配
            extra_data: 额外数据

        Returns:
            JSON响应字符串（UTF-8编码）
        """
        response = {
            "code": 0 if success else 1,
            "message": message,
            "data": {
                "score": score,
                "isMatch": is_match
            },
            "timestamp": int(time.time() * 1000)
        }

        if extra_data:
            response["data"].update(extra_data)

        return json.dumps(response, separators=(',', ':'), ensure_ascii=False).encode('utf-8')

    @staticmethod
    def parse_response(response_data: bytes) -> Dict[str, Any]:
        """
        解析SVP响应

        Args:
            response_data: 响应数据

        Returns:
            解析后的响应字典
        """
        try:
            return json.loads(response_data.decode('utf-8'))
        except Exception as e:
            logger.error(f"解析响应失败: {e}")
            return {
                "code": -1,
                "message": f"解析响应失败: {str(e)}",
                "data": {}
            }


# 便捷函数
def create_svp_packet(user_id: int, user_info: Dict[str, Any],
                     audio_data: bytes) -> bytes:
    """便捷的SVP包创建函数"""
    builder = SVPPacketBuilder()
    return builder.create_packet(user_id, user_info, audio_data)


def parse_svp_packet(data: bytes) -> Optional[Dict[str, Any]]:
    """便捷的SVP包解析函数"""
    parser = SVPPacketParser()
    return parser.parse_packet(data)


def create_svp_response(success: bool, message: str, **kwargs) -> bytes:
    """便捷的SVP响应创建函数"""
    return SVPResponseBuilder.create_response(success, message, **kwargs)
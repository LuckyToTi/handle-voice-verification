#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
VPCM (Voice PCM Protocol) 协议实现
根据TCP音频传输协议实施方案实现完整的二进制协议
"""

import struct
import time
from typing import Optional, Dict, Any, Tuple
from dataclasses import dataclass
from logger_config import get_logger

logger = get_logger(__name__)

# 协议常量
PROTOCOL_MAGIC = b'VPCM'
PROTOCOL_VERSION = 1
E27V_MAX_CHUNK_SIZE = 1460  # E27V TCP MSS限制
VPCM_HEADER_SIZE = 28       # VPCM包头大小
USER_INFO_SIZE = 256        # user_id(4) + user_info(255) - 扩展以支持完整JSON
USER_INFO_DATA_SIZE = 255   # user_info字段大小
FIRST_AUDIO_SIZE = E27V_MAX_CHUNK_SIZE - VPCM_HEADER_SIZE - USER_INFO_SIZE - 4  # 1172
MIDDLE_AUDIO_SIZE = E27V_MAX_CHUNK_SIZE - VPCM_HEADER_SIZE - 4  # 1432

# 包类型定义
PACKET_TYPE_AUDIO_DATA = 0x0001
PACKET_TYPE_AUDIO_END = 0x0002
PACKET_TYPE_RESPONSE = 0x00FF

# 标志位定义
FLAG_FIRST_CHUNK = 0x01
FLAG_LAST_CHUNK = 0x02
FLAG_COMPRESSED = 0x04
FLAG_ENCRYPTED = 0x08
FLAG_RESERVED = 0xF0


@dataclass
class VPCMHeader:
    """VPCM协议头部"""
    magic: bytes          # 4字节: 'VPCM'
    version: int          # 1字节: 协议版本
    flags: int            # 1字节: 标志位
    packet_type: int      # 2字节: 包类型
    sequence: int         # 4字节: 包序号
    total_size: int       # 4字节: 总数据大小
    chunk_size: int       # 4字节: 当前块大小
    chunk_index: int      # 4字节: 当前块索引
    total_chunks: int     # 4字节: 总块数

    def pack(self) -> bytes:
        """打包头部为二进制数据"""
        # 协议头共28字节
        # magic(4) + version(1) + flags(1) + packet_type(2) + sequence(4) + total_size(4) + chunk_size(4) + chunk_index(4) + total_chunks(4) + reserved(4)
        header_data = struct.pack(
            '<4sBBHIIIII',
            self.magic,        # 4 bytes
            self.version,      # 1 byte
            self.flags,        # 1 byte
            self.packet_type,  # 2 bytes
            self.sequence,     # 4 bytes
            self.total_size,   # 4 bytes
            self.chunk_size,   # 4 bytes
            self.chunk_index,  # 4 bytes
            self.total_chunks  # 4 bytes
        )
        return header_data

    @classmethod
    def unpack(cls, data: bytes) -> 'VPCMHeader':
        """从二进制数据解包头部"""
        if len(data) < VPCM_HEADER_SIZE:
            raise ValueError(f"数据太短，无法解包头部: {len(data)} < {VPCM_HEADER_SIZE}")

        magic = data[:4]
        if magic != PROTOCOL_MAGIC:
            raise ValueError(f"无效的魔数: {magic}")

        # 解包时使用相同的格式
        magic_bytes, version, flags, packet_type, sequence, total_size, chunk_size, chunk_index, total_chunks = struct.unpack(
            '<4sBBHIIIII',
            data[:VPCM_HEADER_SIZE]
        )

        return cls(
            magic=magic_bytes,
            version=version,
            flags=flags,
            packet_type=packet_type,
            sequence=sequence,
            total_size=total_size,
            chunk_size=chunk_size,
            chunk_index=chunk_index,
            total_chunks=total_chunks
        )


@dataclass
class VPCMChunkConfig:
    """分包配置"""
    total_size: int          # 总数据大小
    chunk_size: int          # 分包大小
    first_chunk_audio: int   # 第一个包音频数据大小
    middle_chunk_audio: int  # 中间包音频数据大小
    total_chunks: int        # 总包数
    remaining_last: int      # 最后一个包的剩余大小


def calculate_chunks(audio_size: int) -> VPCMChunkConfig:
    """计算分包参数"""
    config = VPCMChunkConfig(
        total_size=audio_size,
        chunk_size=E27V_MAX_CHUNK_SIZE,
        first_chunk_audio=FIRST_AUDIO_SIZE,
        middle_chunk_audio=MIDDLE_AUDIO_SIZE,
        total_chunks=0,
        remaining_last=0
    )

    # 计算总包数
    if audio_size <= config.first_chunk_audio:
        config.total_chunks = 1
    else:
        remaining = audio_size - config.first_chunk_audio
        config.total_chunks = 1 + (remaining + config.middle_chunk_audio - 1) // config.middle_chunk_audio

    # 计算最后一个包的剩余大小
    if config.total_chunks == 1:
        config.remaining_last = audio_size
    else:
        audio_after_first = audio_size - config.first_chunk_audio
        if config.total_chunks > 2:
            full_middle_chunks = (config.total_chunks - 3)
            audio_after_middle = audio_after_first - full_middle_chunks * config.middle_chunk_audio
        else:
            audio_after_middle = audio_after_first
        config.remaining_last = audio_after_middle % config.middle_chunk_audio if audio_after_middle >= config.middle_chunk_audio else audio_after_middle

    return config


def calculate_crc32(data: bytes) -> int:
    """计算CRC32校验码"""
    import zlib
    return zlib.crc32(data) & 0xFFFFFFFF


class VPCMPacketBuilder:
    """VPCM数据包构建器"""

    def __init__(self):
        self.sequence_counter = 0

    def get_next_sequence(self) -> int:
        """获取下一个序号"""
        self.sequence_counter += 1
        return self.sequence_counter

    def create_first_chunk(self, user_id: int, user_info: str, audio_data: bytes,
                          config: VPCMChunkConfig) -> bytes:
        """创建第一个分包"""
        # 创建包头
        header = VPCMHeader(
            magic=PROTOCOL_MAGIC,
            version=PROTOCOL_VERSION,
            flags=FLAG_FIRST_CHUNK,
            packet_type=PACKET_TYPE_AUDIO_DATA,
            sequence=self.get_next_sequence(),
            total_size=config.total_size,
            chunk_size=4 + USER_INFO_DATA_SIZE + config.first_chunk_audio,
            chunk_index=0,
            total_chunks=config.total_chunks
        )

        # 构建数据包
        packet = bytearray()
        packet.extend(header.pack())

        # 添加用户信息
        packet.extend(struct.pack('<I', user_id))
        user_info_bytes = user_info.encode('utf-8')[:255]
        packet.extend(user_info_bytes.ljust(255, b'\0'))

        # 添加音频数据
        audio_chunk = audio_data[:config.first_chunk_audio]
        packet.extend(audio_chunk)

        # 计算并添加CRC32
        user_data = packet[VPCM_HEADER_SIZE:VPCM_HEADER_SIZE + header.chunk_size]
        crc32 = calculate_crc32(user_data)
        packet.extend(struct.pack('<I', crc32))

        return bytes(packet)

    def create_middle_chunk(self, chunk_index: int, audio_data: bytes,
                           audio_size: int, config: VPCMChunkConfig) -> bytes:
        """创建中间分包"""
        # 确定是否是最后一个包
        is_last = (chunk_index == config.total_chunks - 1)
        flags = 0
        if is_last:
            flags = FLAG_LAST_CHUNK

        # 创建包头
        header = VPCMHeader(
            magic=PROTOCOL_MAGIC,
            version=PROTOCOL_VERSION,
            flags=flags,
            packet_type=PACKET_TYPE_AUDIO_DATA,
            sequence=self.get_next_sequence(),
            total_size=config.total_size,
            chunk_size=audio_size,
            chunk_index=chunk_index,
            total_chunks=config.total_chunks
        )

        # 构建数据包
        packet = bytearray()
        packet.extend(header.pack())

        # 添加音频数据
        packet.extend(audio_data[:audio_size])

        # 计算并添加CRC32
        audio_chunk = packet[VPCM_HEADER_SIZE:VPCM_HEADER_SIZE + audio_size]
        crc32 = calculate_crc32(audio_chunk)
        packet.extend(struct.pack('<I', crc32))

        return bytes(packet)

    def create_response(self, sequence: int, success: bool, message: str,
                       score: float = 0.0, is_match: bool = False) -> bytes:
        """创建响应包"""
        # 构建响应数据
        response_data = {
            'success': success,
            'message': message,
            'score': score,
            'isMatch': is_match,
            'timestamp': int(time.time())
        }

        response_json = json.dumps(response_data, ensure_ascii=False).encode('utf-8')

        # 创建包头
        header = VPCMHeader(
            magic=PROTOCOL_MAGIC,
            version=PROTOCOL_VERSION,
            flags=0,
            packet_type=PACKET_TYPE_RESPONSE,
            sequence=sequence,
            total_size=len(response_json),
            chunk_size=len(response_json),
            chunk_index=0,
            total_chunks=1
        )

        # 构建数据包
        packet = bytearray()
        packet.extend(header.pack())
        packet.extend(response_json)

        # 添加CRC32校验码
        crc32 = calculate_crc32(response_json)
        packet.extend(struct.pack('<I', crc32))

        return bytes(packet)


class VPCMPacketParser:
    """VPCM数据包解析器"""

    def __init__(self):
        self.chunks = {}  # 存储接收到的分包
        self.expected_total_chunks = 0
        self.received_chunks = 0

    def parse_packet(self, data: bytes) -> Tuple[Optional[VPCMHeader], Optional[bytes]]:
        """解析数据包"""
        try:
            if len(data) < VPCM_HEADER_SIZE:
                logger.warning(f"数据包太短: {len(data)} bytes")
                return None, None

            # 解析头部
            header = VPCMHeader.unpack(data[:VPCM_HEADER_SIZE])

            # 验证包完整性
            expected_size = VPCM_HEADER_SIZE + header.chunk_size + 4  # +4 for CRC32
            if len(data) < expected_size:
                logger.warning(f"数据包不完整: {len(data)} < {expected_size}")
                return None, None

            # 提取数据部分
            payload = data[VPCM_HEADER_SIZE:VPCM_HEADER_SIZE + header.chunk_size]

            # 验证CRC32
            received_crc = struct.unpack('<I', data[expected_size-4:expected_size])[0]
            calculated_crc = calculate_crc32(payload)

            if received_crc != calculated_crc:
                logger.error(f"CRC32校验失败: received=0x{received_crc:08x}, calculated=0x{calculated_crc:08x}")
                return None, None

            return header, payload

        except Exception as e:
            logger.error(f"解析数据包失败: {e}")
            return None, None

    def add_chunk(self, header: VPCMHeader, payload: bytes) -> bool:
        """添加分包到缓冲区"""
        try:
            # 初始化新的数据流
            if header.flags & FLAG_FIRST_CHUNK:
                self.chunks.clear()
                self.expected_total_chunks = header.total_chunks
                self.received_chunks = 0

                # 解析第一个包的用户信息
                if len(payload) >= 4:
                    user_id = struct.unpack('<I', payload[:4])[0]
                    user_info = payload[4:259].decode('utf-8').rstrip('\0')
                    audio_data = payload[259:]

                    self.chunks[0] = {
                        'user_id': user_id,
                        'user_info': user_info,
                        'audio_data': audio_data
                    }
                else:
                    logger.error("第一个包的用户信息不完整")
                    return False
            else:
                # 中间包或最后一个包
                if header.total_chunks != self.expected_total_chunks:
                    logger.error(f"包总数不匹配: expected={self.expected_total_chunks}, received={header.total_chunks}")
                    return False

                self.chunks[header.chunk_index] = {
                    'audio_data': payload
                }

            self.received_chunks += 1

            # 检查是否接收完成
            if header.flags & FLAG_LAST_CHUNK:
                return self.is_complete()

            return False

        except Exception as e:
            logger.error(f"添加分包失败: {e}")
            return False

    def is_complete(self) -> bool:
        """检查是否接收完所有分包"""
        return self.received_chunks >= self.expected_total_chunks and self.expected_total_chunks > 0

    def reassemble(self) -> Optional[Dict[str, Any]]:
        """重组完整的音频数据"""
        try:
            if not self.is_complete():
                logger.warning(f"分包不完整: {self.received_chunks}/{self.expected_total_chunks}")
                return None

            # 获取第一个包的用户信息
            if 0 not in self.chunks:
                logger.error("缺少第一个包")
                return None

            first_chunk = self.chunks[0]
            user_id = first_chunk['user_id']
            user_info = first_chunk['user_info']
            audio_data = bytearray(first_chunk['audio_data'])

            # 按序号合并音频数据
            for i in range(1, self.expected_total_chunks):
                if i not in self.chunks:
                    logger.error(f"缺少第{i}个包")
                    return None

                audio_data.extend(self.chunks[i]['audio_data'])

            # 清理缓冲区
            self.chunks.clear()
            self.expected_total_chunks = 0
            self.received_chunks = 0

            return {
                'user_id': user_id,
                'user_info': user_info,
                'audio_data': bytes(audio_data),
                'total_size': len(audio_data)
            }

        except Exception as e:
            logger.error(f"重组数据失败: {e}")
            return None

    def clear(self):
        """清空缓冲区"""
        self.chunks.clear()
        self.expected_total_chunks = 0
        self.received_chunks = 0


# 导入json模块（用于响应包）
import json
import zlib
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
声纹验证TCP服务器 - VPCM协议版本
支持完整的48包分包传输和重组
"""

import asyncio
import json
import time
import base64
import sys
import os
from typing import Dict, Optional, Any
from collections import defaultdict

# 导入必要模块
from voiceprint_verifier import VoiceprintVerifier
from audio_converter import get_converter
from logger_config import setup_logging, get_logger
from vpcm_protocol import VPCMPacketParser, VPCMPacketBuilder, PACKET_TYPE_AUDIO_DATA

# 配置日志系统
is_production = os.getenv('ENVIRONMENT', 'production').lower() == 'production'
setup_logging(app_name='voiceprint_vpcm_server', is_production=is_production)
logger = get_logger(__name__)

# 服务器配置
CONFIG = {
    'HOST': '0.0.0.0',
    'PORT': 16666,
    'MAX_PACKET_SIZE': 500 * 1024,  # 500KB
    'TIMEOUT': 30,
    'MAX_CLIENTS': 100  # 最大并发客户端数
}


class VPCMClientSession:
    """VPCM客户端会话管理"""

    def __init__(self, client_address):
        self.client_address = client_address
        self.parser = VPCMPacketParser()
        self.packet_builder = VPCMPacketBuilder()
        self.last_activity = time.time()
        self.chunks_received = 0
        self.total_chunks_expected = 0

    def update_activity(self):
        """更新活动时间"""
        self.last_activity = time.time()

    def is_timeout(self, timeout_seconds=60):
        """检查是否超时"""
        return time.time() - self.last_activity > timeout_seconds


class VoiceprintVerificationVPCMServer:
    """声纹验证TCP服务器 - VPCM协议版本"""

    def __init__(self):
        self.host = CONFIG['HOST']
        self.port = CONFIG['PORT']
        self.server = None
        self.running = False

        # 客户端会话管理
        self.client_sessions = {}  # client_address -> VPCMClientSession

        # 初始化核心组件
        self.verifier = VoiceprintVerifier()
        self.audio_converter = get_converter()

        # 统计信息
        self.stats = {
            'total_connections': 0,
            'active_connections': 0,
            'total_packets': 0,
            'total_audio_received': 0,
            'successful_verifications': 0,
            'failed_verifications': 0,
            'crc_errors': 0,
            'timeout_errors': 0,
            'start_time': time.time()
        }

        logger.info("VPCM声纹验证TCP服务器初始化完成")

    async def start(self):
        """启动服务器"""
        try:
            self.server = await asyncio.start_server(
                self.handle_client,
                self.host,
                self.port
            )

            self.running = True
            logger.info(f"VPCM TCP服务器启动成功 - 监听 {self.host}:{self.port}")

            # 启动清理任务
            asyncio.create_task(self.cleanup_sessions())

            # 统计输出任务（仅开发环境）
            if not is_production:
                asyncio.create_task(self.stats_printer())

            async with self.server:
                await self.server.serve_forever()

        except Exception as e:
            logger.error(f"启动服务器失败: {e}")
            raise

    async def stop(self):
        """停止服务器"""
        if self.server:
            self.server.close()
            self.running = False
            logger.info("服务器已停止")

    async def handle_client(self, reader, writer):
        """处理客户端连接"""
        client_address = writer.get_extra_info('peername')
        logger.info(f"新客户端连接: {client_address}")

        # 检查连接数限制
        if len(self.client_sessions) >= CONFIG['MAX_CLIENTS']:
            logger.warning(f"达到最大连接数限制: {CONFIG['MAX_CLIENTS']}")
            writer.close()
            await writer.wait_closed()
            return

        # 创建客户端会话
        session = VPCMClientSession(client_address)
        self.client_sessions[client_address] = session

        self.stats['total_connections'] += 1
        self.stats['active_connections'] += 1

        try:
            while self.running:
                # 读取数据包（先读取头部）
                header_data = await asyncio.wait_for(
                    reader.read(28),  # 读取28字节头部
                    timeout=CONFIG['TIMEOUT']
                )

                if not header_data:
                    logger.info(f"客户端 {client_address} 连接关闭")
                    break

                # 验证魔数
                if len(header_data) < 4 or header_data[:4] != b'VPCM':
                    logger.warning(f"客户端 {client_address} 发送了无效的协议头")
                    break

                # 解析头部获取包大小信息
                import struct
                magic = header_data[:4]
                version = header_data[4]
                flags = header_data[5]
                packet_type = struct.unpack('<H', header_data[6:8])[0]
                sequence = struct.unpack('<I', header_data[8:12])[0]
                total_size = struct.unpack('<I', header_data[12:16])[0]
                chunk_size = struct.unpack('<I', header_data[16:20])[0]

                logger.debug(f"接收包头: magic={magic}, version={version}, type={packet_type}, "
                           f"chunk_size={chunk_size}")

                # 读取剩余数据（payload + CRC32）
                remaining_size = chunk_size + 4  # +4 for CRC32
                remaining_data = bytearray()

                while len(remaining_data) < remaining_size:
                    chunk = await asyncio.wait_for(
                        reader.read(remaining_size - len(remaining_data)),
                        timeout=CONFIG['TIMEOUT']
                    )
                    if not chunk:
                        break
                    remaining_data.extend(chunk)

                if len(remaining_data) < remaining_size:
                    logger.error(f"数据包不完整: 期望{remaining_size} bytes, 实际{len(remaining_data)} bytes")
                    break

                # 组合完整数据包
                full_packet = header_data + bytes(remaining_data)
                session.update_activity()
                self.stats['total_packets'] += 1

                # 解析数据包
                header, payload = session.parser.parse_packet(full_packet)
                if not header:
                    logger.error(f"解析数据包失败: {client_address}")
                    continue

                # 处理音频数据包
                if header.packet_type == PACKET_TYPE_AUDIO_DATA:
                    session.chunks_received += 1

                    # 添加到分包缓冲区
                    if session.parser.add_chunk(header, payload):
                        # 检查是否接收完成
                        if session.parser.is_complete():
                            logger.info(f"客户端 {client_address} 音频数据接收完成: "
                                       f"{session.chunks_received} 包")

                            # 重组数据
                            complete_data = session.parser.reassemble()
                            if complete_data:
                                await self.process_complete_audio(complete_data, session, writer)
                            else:
                                logger.error(f"重组音频数据失败: {client_address}")

                            # 重置会话状态，准备下一次传输
                            session.chunks_received = 0

        except asyncio.TimeoutError:
            logger.error(f"客户端 {client_address} 超时")
            self.stats['timeout_errors'] += 1
        except Exception as e:
            logger.error(f"处理客户端 {client_address} 错误: {e}")
        finally:
            writer.close()
            await writer.wait_closed()

            # 清理会话
            if client_address in self.client_sessions:
                del self.client_sessions[client_address]

            self.stats['active_connections'] -= 1
            logger.info(f"客户端断开: {client_address}")

    async def process_complete_audio(self, complete_data: Dict[str, Any],
                                   session: VPCMClientSession, writer):
        """处理完整的音频数据"""
        try:
            user_id = complete_data['user_id']
            user_info = complete_data['user_info']
            audio_data = complete_data['audio_data']
            total_size = complete_data['total_size']

            logger.info(f"处理音频数据: user_id={user_id}, size={total_size} bytes")
            self.stats['total_audio_received'] += total_size

            # 从user_info中解析JSON数据（兼容旧的JSON格式）
            device_id = user_info
            feature_id = "default_feature"
            group_id = None  # 初始化为None

            logger.info(f"接收到的原始user_info: {user_info}")

            try:
                # 尝试解析为JSON
                import json
                parsed_info = json.loads(user_info)
                device_id = parsed_info.get('device_id', device_id)
                feature_id = parsed_info.get('feature_id', feature_id)
                group_id = parsed_info.get('group_id')
                logger.info(f"解析JSON成功: device_id={device_id}, feature_id={feature_id}, group_id={group_id}")
            except Exception as e:
                # 如果不是JSON，使用默认值
                logger.warning(f"解析JSON失败: {e}")
                group_id = None

            # 如果group_id仍然为None，使用默认值
            if group_id is None:
                group_id = f"device_{user_id}"
                logger.warning(f"使用默认group_id: {group_id}")

            logger.info(f"最终使用参数: device_id={device_id}, feature_id={feature_id}, group_id={group_id}")

            # 调用声纹验证
            result = await self.verifier.verify_voiceprint(
                user_id=str(user_id),
                device_id=str(device_id),
                group_id=group_id,
                feature_id=feature_id,
                pcm_data=audio_data
            )

            # 更新统计
            if result.get('success'):
                self.stats['successful_verifications'] += 1
            else:
                self.stats['failed_verifications'] += 1

            # 发送响应
            response_packet = session.packet_builder.create_response(
                sequence=1,  # 使用固定的响应序列号
                success=result.get('success', False),
                message=result.get('message', ''),
                score=result.get('score', 0.0),
                is_match=result.get('isMatch', False)
            )

            writer.write(response_packet)
            await writer.drain()

            logger.info(f"验证完成: user_id={user_id}, success={result.get('success')}, "
                       f"score={result.get('score', 0):.2f}")

        except Exception as e:
            logger.error(f"处理音频数据异常: {e}")
            self.stats['failed_verifications'] += 1

            # 发送错误响应
            response_packet = session.packet_builder.create_response(
                sequence=1,
                success=False,
                message=f"处理失败: {str(e)}"
            )
            writer.write(response_packet)
            await writer.drain()

    async def cleanup_sessions(self):
        """清理超时的会话"""
        while self.running:
            await asyncio.sleep(30)  # 每30秒检查一次

            current_time = time.time()
            expired_sessions = []

            for addr, session in self.client_sessions.items():
                if session.is_timeout(60):  # 60秒超时
                    expired_sessions.append(addr)

            for addr in expired_sessions:
                logger.info(f"清理超时会话: {addr}")
                del self.client_sessions[addr]
                self.stats['active_connections'] = max(0, self.stats['active_connections'] - 1)

    async def stats_printer(self):
        """定期输出统计信息（仅开发环境）"""
        while self.running:
            await asyncio.sleep(60)

            uptime = time.time() - self.stats['start_time']

            logger.info("=== VPCM服务器统计 ===")
            logger.info(f"运行时间: {uptime:.0f}秒")
            logger.info(f"总连接数: {self.stats['total_connections']}")
            logger.info(f"活跃连接: {self.stats['active_connections']}")
            logger.info(f"总数据包: {self.stats['total_packets']}")
            logger.info(f"接收音频: {self.stats['total_audio_received'] / 1024:.1f} KB")
            logger.info(f"成功验证: {self.stats['successful_verifications']}")
            logger.info(f"失败验证: {self.stats['failed_verifications']}")
            logger.info(f"CRC错误: {self.stats['crc_errors']}")
            logger.info(f"超时错误: {self.stats['timeout_errors']}")

            if self.stats['total_packets'] > 0:
                success_rate = self.stats['successful_verifications'] / max(1, self.stats['successful_verifications'] + self.stats['failed_verifications']) * 100
                logger.info(f"验证成功率: {success_rate:.1f}%")

            logger.info("=====================")


async def main():
    """主函数"""
    logger.info("启动VPCM声纹验证TCP服务器...")

    # 检查配置
    try:
        from voiceprint_verifier import XFYUN_CONFIG
        if XFYUN_CONFIG['APP_ID'] == 'YOUR_APP_ID':
            logger.error("错误: 请配置正确的讯飞云API密钥")
            return
    except ImportError:
        logger.error("错误: 无法导入配置文件")
        return

    server = VoiceprintVerificationVPCMServer()

    try:
        await server.start()
    except KeyboardInterrupt:
        logger.info("收到中断信号，正在停止服务器...")
        await server.stop()
    except Exception as e:
        logger.error(f"服务器运行错误: {e}")
        await server.stop()


if __name__ == '__main__':
    asyncio.run(main())
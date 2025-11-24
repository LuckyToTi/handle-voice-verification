#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
声纹验证TCP服务器
只实现声纹验证功能，不包含注册
"""

import asyncio
import json
import time
import struct
import base64
import sys
import os
from typing import Dict, Optional, Any
import aiohttp

# 导入必要模块
from voiceprint_verifier import VoiceprintVerifier
from audio_converter import get_converter
from logger_config import setup_logging, get_logger

# 配置日志系统
is_production = os.getenv('ENVIRONMENT', 'production').lower() == 'production'
setup_logging(app_name='voiceprint_verification_server', is_production=is_production)
logger = get_logger(__name__)

# 服务器配置
CONFIG = {
    'HOST': '0.0.0.0',
    'PORT': 16666,
    'MAX_PACKET_SIZE': 500 * 1024,  # 500KB
    'TIMEOUT': 30,
}

# 协议常量
PROTOCOL_MAGIC = 0x5650434D  # 'VPCM'
PROTOCOL_VERSION = 1


class ProtocolHandler:
    """协议处理器"""

    @staticmethod
    def parse_request(data: bytes) -> Optional[Dict[str, Any]]:
        """解析验证请求数据"""
        try:
            # 协议格式：4字节魔数 + 4字节版本 + 4字节长度 + JSON数据
            if len(data) < 12:
                logger.warning(f"数据太短: {len(data)} bytes")
                return None

            magic = struct.unpack('<I', data[:4])[0]
            if magic != PROTOCOL_MAGIC:
                logger.warning(f"无效的魔数: 0x{magic:08x}")
                return None

            version = struct.unpack('<I', data[4:8])[0]
            if version != PROTOCOL_VERSION:
                logger.warning(f"不支持的协议版本: {version}")
                return None

            length = struct.unpack('<I', data[8:12])[0]
            if len(data) < 12 + length:
                logger.warning(f"数据不完整: 实际{len(data)} < 期望{12+length}")
                return None

            json_data = data[12:12+length].decode('utf-8')
            request = json.loads(json_data)

            # 验证必要字段
            required_fields = ['user_id', 'device_id', 'feature_id', 'audio']
            for field in required_fields:
                if field not in request:
                    logger.warning(f"缺少必要字段: {field}")
                    return None

            # group_id是可选的，如果不存在则使用默认值
            if 'group_id' not in request:
                request['group_id'] = f'device_{request.get("device_id", "default")}'

            logger.info(f"收到验证请求: user_id={request.get('user_id')}, audio_size={len(request.get('audio', ''))}")
            return request

        except Exception as e:
            logger.error(f"解析请求失败: {e}")
            return None

    @staticmethod
    def create_response(response: Dict[str, Any]) -> bytes:
        """创建响应数据"""
        try:
            json_data = json.dumps(response, ensure_ascii=False).encode('utf-8')
            # 魔数 + 版本 + 长度 + JSON数据
            response_data = struct.pack('<III', PROTOCOL_MAGIC, PROTOCOL_VERSION, len(json_data))
            response_data += json_data
            return response_data
        except Exception as e:
            logger.error(f"创建响应失败: {e}")
            error_json = b'{"success":false,"error":"internal_error"}'
            response_data = struct.pack('<III', PROTOCOL_MAGIC, PROTOCOL_VERSION, len(error_json))
            return response_data + error_json


class VoiceprintVerificationServer:
    """声纹验证TCP服务器"""

    def __init__(self):
        self.host = CONFIG['HOST']
        self.port = CONFIG['PORT']
        self.server = None
        self.running = False

        # 初始化核心组件
        self.verifier = VoiceprintVerifier()
        self.audio_converter = get_converter()
        self.protocol_handler = ProtocolHandler()

        # 统计信息
        self.stats = {
            'total_connections': 0,
            'active_connections': 0,
            'total_requests': 0,
            'successful_verifications': 0,
            'failed_verifications': 0,
            'start_time': time.time()
        }

        logger.info("声纹验证TCP服务器初始化完成")

    async def start(self):
        """启动服务器"""
        try:
            self.server = await asyncio.start_server(
                self.handle_client,
                self.host,
                self.port
            )

            self.running = True
            logger.info(f"TCP服务器启动成功 - 监听 {self.host}:{self.port}")

            # 统计输出任务（仅在生产环境）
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

        self.stats['total_connections'] += 1
        self.stats['active_connections'] += 1

        try:
            # 读取协议头（12字节）
            header_data = await asyncio.wait_for(reader.read(12), timeout=CONFIG['TIMEOUT'])

            if not header_data or len(header_data) < 12:
                logger.warning(f"客户端 {client_address} 连接异常")
                return

            # 解析头部
            magic = struct.unpack('<I', header_data[:4])[0]
            version = struct.unpack('<I', header_data[4:8])[0]
            length = struct.unpack('<I', header_data[8:12])[0]

            # 验证协议
            if magic != PROTOCOL_MAGIC or version != PROTOCOL_VERSION:
                logger.error(f"协议不匹配: magic=0x{magic:08x}, version={version}")
                return

            # 读取JSON数据
            if length > 0:
                json_data = bytearray()
                remaining = length

                # 分块读取大数据
                while remaining > 0:
                    chunk_size = min(remaining, 8192)
                    chunk = await asyncio.wait_for(reader.read(chunk_size), timeout=CONFIG['TIMEOUT'])

                    if not chunk:
                        logger.error(f"连接意外关闭")
                        return

                    json_data.extend(chunk)
                    remaining -= len(chunk)

                # 组合完整数据
                data = header_data + bytes(json_data)
            else:
                data = header_data

            logger.info(f"接收数据完成: {len(data)} bytes")
            self.stats['total_requests'] += 1

            # 解析请求
            request = self.protocol_handler.parse_request(data)
            if not request:
                response = {'success': False, 'error': '无效的请求格式'}
            else:
                # 处理验证请求
                response = await self.process_verification(request)

            # 发送响应
            response_data = self.protocol_handler.create_response(response)
            writer.write(response_data)
            await writer.drain()

            # 更新统计
            if response.get('success'):
                self.stats['successful_verifications'] += 1
            else:
                self.stats['failed_verifications'] += 1

        except asyncio.TimeoutError:
            logger.error(f"客户端超时: {client_address}")
            self.stats['failed_verifications'] += 1
        except Exception as e:
            logger.error(f"处理客户端错误: {e}")
            self.stats['failed_verifications'] += 1
        finally:
            writer.close()
            await writer.wait_closed()
            self.stats['active_connections'] -= 1

    async def process_verification(self, request: Dict[str, Any]) -> Dict[str, Any]:
        """处理声纹验证请求"""
        try:
            user_id = request['user_id']
            device_id = request['device_id']
            feature_id = request['feature_id']
            group_id = request.get('group_id', f'device_{device_id}')

            logger.info(f"验证声纹: user_id={user_id}, group_id={group_id}")

            # 解码音频数据
            try:
                audio_data = base64.b64decode(request['audio'])
                logger.debug(f"音频数据解码成功: {len(audio_data)} bytes")
            except Exception as e:
                return {'success': False, 'error': f'音频数据解码失败: {str(e)}'}

            # 调用讯飞云验证
            try:
                result = await self.verifier.verify_voiceprint(
                    user_id=user_id,
                    device_id=device_id,
                    group_id=group_id,
                    feature_id=feature_id,
                    pcm_data=audio_data
                )

                logger.info(f"验证完成: score={result.get('score', 0):.2f}")
                return result

            except Exception as e:
                logger.error(f"验证失败: {e}")
                return {'success': False, 'error': f'声纹验证失败: {str(e)}'}

        except Exception as e:
            logger.error(f"处理验证请求异常: {e}")
            return {'success': False, 'error': str(e)}

    async def stats_printer(self):
        """定期输出统计信息（仅开发环境）"""
        while self.running:
            await asyncio.sleep(60)

            uptime = time.time() - self.stats['start_time']
            logger.info(f"统计 - 运行时间:{uptime:.0f}s 连接:{self.stats['total_connections']} "
                       f"请求:{self.stats['total_requests']} 成功:{self.stats['successful_verifications']}")


async def main():
    """主函数"""
    logger.info("启动声纹验证TCP服务器...")

    # 检查配置
    try:
        from voiceprint_verifier import XFYUN_CONFIG
        if XFYUN_CONFIG['APP_ID'] == 'YOUR_APP_ID':
            logger.error("错误: 请配置正确的讯飞云API密钥")
            return
    except ImportError:
        logger.error("错误: 无法导入配置文件")
        return

    server = VoiceprintVerificationServer()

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
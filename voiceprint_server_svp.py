#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
简化协议声纹验证服务器
使用SVP (Simplified Voice Protocol) 协议：[30字节头] + [用户信息JSON] + [音频数据]
"""

import asyncio
import json
import time
from typing import Optional, Dict, Any

from voiceprint_verifier import VoiceprintVerifier
from voiceprint_protocol_svp import SVPHeader, SVPResponseBuilder
from logger_config import setup_logging, get_logger

# 配置日志
setup_logging(app_name='svp_verification_server', is_production=False)
logger = get_logger(__name__)

# 服务器配置
CONFIG = {
    'HOST': '127.0.0.1',
    'PORT': 16666,
    'TIMEOUT': 30,
    'MAX_CLIENTS': 100
}


class SVPVerificationServer:
    """简化协议声纹验证服务器"""

    def __init__(self):
        self.host = CONFIG['HOST']
        self.port = CONFIG['PORT']
        self.server = None
        self.running = False
        # 移除parser，不需要重复解析
        self.response_builder = SVPResponseBuilder()

        # 初始化核心组件（与VPCM服务器保持一致）
        from voiceprint_verifier import VoiceprintVerifier
        from audio_converter import get_converter
        self.verifier = VoiceprintVerifier()
        self.audio_converter = get_converter()

        # 统计信息
        self.stats = {
            'total_connections': 0,
            'active_connections': 0,
            'total_requests': 0,
            'total_audio_received': 0,
            'successful_verifications': 0,
            'failed_verifications': 0,
            'protocol_errors': 0,
            'start_time': time.time()
        }

        logger.info("简化协议声纹验证服务器初始化完成")

    async def start(self):
        """启动服务器"""
        try:
            self.server = await asyncio.start_server(
                self.handle_client,
                self.host,
                self.port
            )

            self.running = True
            logger.info(f"🚀 简化协议服务器启动成功 - 监听 {self.host}:{self.port}")
            logger.info(f"   - 协议: SVP (Simplified Voice Protocol)")
            logger.info(f"   - 最大客户端: {CONFIG['MAX_CLIENTS']}")
            logger.info(f"   - 超时时间: {CONFIG['TIMEOUT']}秒")

            # 启动统计输出任务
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
        logger.info(f"📥 新客户端连接: {client_address}")

        # 检查连接数限制
        if self.stats['active_connections'] >= CONFIG['MAX_CLIENTS']:
            logger.warning(f"⚠️ 达到最大连接数限制: {CONFIG['MAX_CLIENTS']}")
            writer.close()
            await writer.wait_closed()
            return

        self.stats['total_connections'] += 1
        self.stats['active_connections'] += 1

        try:
            # 添加连接状态检查
            logger.info(f"🔌 开始读取协议头...")

            # 读取协议头 (28字节)
            try:
                header_data = await asyncio.wait_for(
                    reader.readexactly(28),
                    timeout=CONFIG['TIMEOUT']
                )
            except asyncio.IncompleteReadError as e:
                if e.partial == 0:
                    logger.error(f"❌ 客户端未发送任何数据，可能立即断开连接")
                    logger.error(f"   - 连接状态: {'已建立' if reader else '已断开'}")
                else:
                    logger.error(f"❌ 数据不完整: 只收到 {e.partial} bytes，期望 28 bytes")
                raise
            except asyncio.TimeoutError:
                logger.error(f"⏰ 读取协议头超时 ({CONFIG['TIMEOUT']}秒)")
                raise

            # 添加调试日志
            logger.info(f"📋 接收协议头: {len(header_data)} bytes")
            logger.info(f"   - 原始数据: {header_data.hex()}")

            # 解析协议头
            try:
                header = SVPHeader.unpack(header_data)
                logger.info(f"📋 协议头解析成功:")
                logger.info(f"   - audio_len: {header.audio_len}")
                logger.info(f"   - user_len: {header.user_len}")
                logger.info(f"   - total_len: {header.total_len}")
                logger.info(f"   - timestamp: {header.timestamp}")

                # 验证数据长度的合理性
                if header.audio_len > 10 * 1024 * 1024:  # 10MB限制
                    logger.error(f"❌ 音频数据长度异常: {header.audio_len} bytes")
                    await self._send_error_response(writer, "音频数据长度异常")
                    return

                if header.user_len > 4096:  # 4KB限制
                    logger.error(f"❌ 用户信息长度异常: {header.user_len} bytes")
                    await self._send_error_response(writer, "用户信息长度异常")
                    return
            except Exception as e:
                self.stats['protocol_errors'] += 1
                logger.error(f"❌ 协议头解析失败: {e}")
                await self._send_error_response(writer, "协议头错误")
                return

            # 读取剩余数据
            total_data_len = header.user_len + header.audio_len
            if total_data_len > 0:
                remaining_data = await asyncio.wait_for(
                    reader.readexactly(total_data_len),
                    timeout=CONFIG['TIMEOUT']
                )
            else:
                remaining_data = b''

            # 直接提取数据（不需要再次解析）
            # 提取用户信息
            user_info_bytes = remaining_data[:header.user_len]
            user_info_json = user_info_bytes.decode('utf-8')

            try:
                user_info = json.loads(user_info_json)
            except json.JSONDecodeError:
                logger.warning("用户信息不是有效JSON，作为字符串处理")
                user_info = {"raw_info": user_info_json}

            # 提取音频数据
            audio_data = remaining_data[header.user_len:header.user_len + header.audio_len]

            # 验证音频数据长度
            if len(audio_data) != header.audio_len:
                logger.error(f"音频数据长度不匹配: {len(audio_data)} != {header.audio_len}")
                await self._send_error_response(writer, "音频数据长度错误")
                return

            # 更新统计
            self.stats['total_requests'] += 1
            self.stats['total_audio_received'] += len(audio_data)

            logger.info(f"🎤 接收到声纹验证请求:")
            logger.info(f"   - 音频大小: {len(audio_data)} bytes")
            # 注释掉用户信息输出，避免敏感信息泄露
            # logger.info(f"   - 用户信息: {user_info_json}")

            # 提取验证参数（严格按照协议文档）
            device_id = user_info.get('device_id', "")
            group_id = user_info.get('group_id', "")
            feature_id = user_info.get('feature_id', "")

            # 执行声纹验证
            logger.info(f"🔍 开始声纹验证...")

            # 调用验证器（自动选择真实或模拟）
            # 为了兼容现有接口，临时使用device_id作为user_id
            result = await self.verifier.verify_voiceprint(
                user_id=device_id,  # 临时使用device_id
                device_id=device_id,
                group_id=group_id,
                feature_id=feature_id,
                pcm_data=audio_data
            )

            # 更新统计
            if result.get('success'):
                self.stats['successful_verifications'] += 1
                logger.info(f"✅ 验证成功: score={result.get('score', 0):.3f}")
            else:
                self.stats['failed_verifications'] += 1
                logger.error(f"❌ 验证失败: {result.get('message', '未知错误')}")

            # 发送成功响应
            response_data = self.response_builder.create_response(
                success=result.get('success', False),
                message=result.get('message', '验证完成'),
                score=result.get('score', 0.0),
                is_match=result.get('isMatch', False)
            )

            writer.write(response_data)
            await writer.drain()

            logger.debug(f"📤 响应已发送: {len(response_data)} bytes")

        except asyncio.TimeoutError:
            logger.error(f"⏰ 客户端 {client_address} 超时")
            self.stats['failed_verifications'] += 1
        except Exception as e:
            logger.error(f"💥 处理客户端 {client_address} 错误: {e}")
            import traceback
            traceback.print_exc()
            self.stats['failed_verifications'] += 1
        finally:
            writer.close()
            await writer.wait_closed()
            self.stats['active_connections'] -= 1
            logger.info(f"📤 客户端断开: {client_address}")

    async def _send_error_response(self, writer, error_message: str):
        """发送错误响应"""
        try:
            response_data = self.response_builder.create_response(
                success=False,
                message=error_message
            )
            writer.write(response_data)
            await writer.drain()
        except Exception as e:
            logger.error(f"发送错误响应失败: {e}")
            pass  # 忽略发送错误

    def print_stats(self):
        """打印统计信息"""
        uptime = time.time() - self.stats['start_time']

        logger.info("\n📊 简化协议服务器统计")
        logger.info("=" * 50)
        logger.info(f"⏱️ 运行时间: {uptime:.0f}秒 ({uptime/3600:.1f}小时)")
        logger.info(f"🔌 总连接数: {self.stats['total_connections']}")
        logger.info(f"🟢 活跃连接: {self.stats['active_connections']}")
        logger.info(f"📨 总请求数: {self.stats['total_requests']}")
        logger.info(f"🎵 接收音频: {self.stats['total_audio_received']/1024:.1f} KB")
        logger.info(f"✅ 成功验证: {self.stats['successful_verifications']}")
        logger.info(f"❌ 失败验证: {self.stats['failed_verifications']}")
        logger.info(f"⚠️ 协议错误: {self.stats['protocol_errors']}")

        if self.stats['total_requests'] > 0:
            success_rate = self.stats['successful_verifications'] / self.stats['total_requests'] * 100
            logger.info(f"📈 验证成功率: {success_rate:.1f}%")

            avg_rate = (self.stats['total_audio_received'] / 1024) / (uptime / 60)  # KB/min
            logger.info(f"💨 平均接收速率: {avg_rate:.1f} KB/min")

        logger.info("=" * 50 + "\n")

    async def stats_printer(self):
        """定期打印统计信息"""
        while self.running:
            await asyncio.sleep(300)  # 每5分钟打印一次
            self.print_stats()


async def main():
    """主函数"""
    logger.info("🚀 启动简化协议声纹验证服务器...")
    logger.info(f"   协议文档: voice_protocol.md")
    logger.info(f"   服务器端口: {CONFIG['PORT']}")

    # 检查配置
    try:
        from voiceprint_verifier import XFYUN_CONFIG
        if XFYUN_CONFIG['APP_ID'] == 'YOUR_APP_ID':
            logger.error("⚠️ 错误: 请配置正确的讯飞云API密钥")
            return
    except ImportError:
        logger.error("⚠️ 错误: 无法导入配置文件")
        return

    server = SVPVerificationServer()

    try:
        await server.start()
    except KeyboardInterrupt:
        logger.info("\n🛑 收到中断信号，正在停止服务器...")
        await server.stop()
        # 打印最终统计
        server.print_stats()
    except Exception as e:
        logger.error(f"💥 服务器运行错误: {e}")
        await server.stop()


if __name__ == '__main__':
    asyncio.run(main())
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SVP协议声纹验证客户端
与VPCM客户端保持一致的接口和参数
"""

import asyncio
import json
import time
import os
import sys
import struct
import math
import argparse
from typing import Optional

from voiceprint_protocol_svp import SVPHeader, SVPPacketBuilder, SVPResponseBuilder
from logger_config import setup_logging, get_logger

# 配置日志
setup_logging(app_name='svp_test_client', is_production=False)
logger = get_logger(__name__)

# 测试配置
TEST_CONFIG = {
    'HOST': 'localhost',
    'PORT': 16666,
    'TIMEOUT': 30
}


class SVPTestClient:
    """SVP协议测试客户端"""

    def __init__(self, host='127.0.0.1', port=166666):
        self.host = host
        self.port = port
        self.packet_builder = SVPPacketBuilder()
        self.response_parser = SVPResponseBuilder()

    def generate_test_audio(self, duration_seconds=4.0, frequency=440.0):
        """
        生成测试音频（PCM 16-bit 16kHz 单声道）

        Args:
            duration_seconds: 持续时间（秒）
            frequency: 频率（Hz）

        Returns:
            PCM音频数据
        """
        sample_rate = 16000
        samples = int(sample_rate * duration_seconds)
        data = []

        for i in range(samples):
            t = i / sample_rate
            # 生成正弦波
            value = int(32767 * math.sin(2 * math.pi * frequency * t))
            data.extend(struct.pack('<h', value))

        return bytes(data)

    def load_audio_file(self, filename: str) -> bytes:
        """
        加载PCM音频文件
        与VPCM客户端保持一致的实现

        Args:
            filename: 文件路径

        Returns:
            PCM音频数据
        """
        try:
            with open(filename, 'rb') as f:
                data = f.read()

            # 跳过可能的头部（前6字节）
            if len(data) > 6 and data[:6] == b'\x00\x00\x00\x00\x00\x02':
                logger.info("检测到头部，跳过前6字节")
                return data[6:]

            return data
        except Exception as e:
            logger.error(f"加载音频文件失败: {e}")
            return None

    async def test_connection(self):
        """测试服务器连接"""
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port),
                timeout=TEST_CONFIG['TIMEOUT']
            )
            writer.close()
            await writer.wait_closed()
            return True
        except Exception as e:
            logger.error(f"连接测试失败: {e}")
            return False

    async def send_audio_svp(self, device_id: str, feature_id: str,
                            group_id: str, audio_data: bytes, user_id: Optional[str] = None) -> dict:
        """
        使用SVP协议发送音频数据

        Args:
            device_id: 设备ID
            feature_id: 特征ID
            group_id: 组ID
            audio_data: 音频数据
            user_id: 用户ID（可选，放入用户信息JSON中）

        Returns:
            服务器响应
        """
        try:
            logger.info(f"连接服务器 {self.host}:{self.port}...")

            # 建立连接
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.port),
                timeout=TEST_CONFIG['TIMEOUT']
            )

            # 记录发送时间
            send_time = time.time()

            # 构建用户信息
            user_info = {
                'device_id': device_id,
                'feature_id': feature_id,
                'group_id': group_id,
                'timestamp': int(time.time())
            }

            # 添加user_id（如果提供）
            if user_id:
                user_info['user_id'] = user_id

            # 构建SVP数据包
            logger.info(f"构建SVP数据包...")
            packet = self.packet_builder.create_packet(
                user_info=user_info,
                audio_data=audio_data
            )

            logger.info(f"数据包构建完成: {len(packet)} bytes")
            logger.info(f"   - 协议头: 28 bytes")
            logger.info(f"   - 用户信息: {len(json.dumps(user_info).encode())} bytes")
            logger.info(f"   - 音频数据: {len(audio_data)} bytes")

            # 发送数据
            writer.write(packet)
            await writer.drain()
            logger.info(f"✅ 数据发送完成，耗时: {(time.time() - send_time)*1000:.1f} ms")

            # 接收响应
            logger.info("⏳ 等待服务器响应...")
            response_data = await asyncio.wait_for(
                reader.read(4096),
                timeout=TEST_CONFIG['TIMEOUT']
            )

            # 计算总耗时
            total_time = (time.time() - send_time) * 1000

            # 解析响应
            response = self.response_parser.parse_response(response_data)

            logger.info(f"📥 收到响应: {len(response_data)} bytes")
            logger.info(f"⏱️ 总耗时: {total_time:.1f} ms")
            logger.info(f"📄 响应内容: {json.dumps(response, ensure_ascii=False, indent=2)}")

            writer.close()
            await writer.wait_closed()

            return response

        except Exception as e:
            logger.error(f"发送音频失败: {e}")
            return {'success': False, 'message': str(e)}

    async def test_large_audio(self, user_id: str, device_id: str, feature_id: str,
                              group_id: str, audio_file: str = None):
        """
        测试音频传输

        Args:
            user_id: 用户ID
            device_id: 设备ID
            feature_id: 特征ID
            group_id: 组ID
            audio_file: 音频文件路径（可选）
        """
        # 生成或加载音频数据
        if audio_file and os.path.exists(audio_file):
            audio_data = self.load_audio_file(audio_file)
            if not audio_data:
                logger.error("无法加载音频文件，使用生成的测试数据")
                audio_data = self.generate_test_audio(4.0)
        else:
            # 生成4秒音频数据（64KB）
            audio_data = self.generate_test_audio(4.0)

        logger.info(f"开始SVP协议测试")
        logger.info(f"音频大小: {len(audio_data)} bytes")

        # 发送音频
        start_time = time.time()
        result = await self.send_audio_svp(
            device_id=device_id,
            feature_id=feature_id,
            group_id=group_id,
            audio_data=audio_data,
            user_id=str(user_id)
        )
        end_time = time.time()

        # 显示结果
        if result.get('code') == 0:
            logger.info(f"✅ 验证成功!")
            logger.info(f"   - 分数: {result.get('data', {}).get('score', 0):.3f}")
            logger.info(f"   - 匹配: {result.get('data', {}).get('isMatch', False)}")
        else:
            logger.error(f"❌ 验证失败: {result.get('message', '未知错误')}")

        logger.info(f"传输时间: {end_time - start_time:.2f} 秒")


async def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='SVP声纹验证测试客户端')
    parser.add_argument('--host', default='127.0.0.1', help='服务器地址')
    parser.add_argument('--port', type=int, default=16666, help='服务器端口')
    parser.add_argument('--audio', help='音频文件路径（可选）')
    parser.add_argument('--user', type=str, default='12345', help='用户ID（字符串）')
    parser.add_argument('--device', default='test_device_001', help='设备ID')
    parser.add_argument('--group', default='voiceprint_OK37140248', help='组ID')  # 与VPCM保持一致
    parser.add_argument('--feature', default='vf_mi9tj4y9_6yx0wr', help='特征ID')  # 与VPCM保持一致

    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("SVP协议声纹验证功能测试")
    logger.info("简化单包传输协议")

    if args.audio:
        logger.info(f"使用音频文件: {args.audio}")
    else:
        logger.info("使用生成的测试音频（64KB）")

    logger.info("=" * 60)

    # 创建客户端
    client = SVPTestClient(args.host, args.port)

    # 测试连接
    if not await client.test_connection():
        logger.error("无法连接到服务器，请确保服务器正在运行")
        return

    # 执行测试
    await client.test_large_audio(
        user_id=args.user,
        device_id=args.device,
        feature_id=args.feature,
        group_id=args.group,
        audio_file=args.audio
    )

    logger.info("\n测试完成！")


if __name__ == '__main__':
    asyncio.run(main())
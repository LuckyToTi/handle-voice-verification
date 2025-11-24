#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
声纹验证测试客户端
用于测试声纹验证TCP服务器
"""

import asyncio
import json
import struct
import base64
import time
import logging
import os
import sys
import argparse

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class VoiceprintTestClient:
    """声纹验证测试客户端"""

    # def __init__(self, host='127.0.0.1', port=16666):
    def __init__(self, host='s4.v100.vip', port=31701):
        self.host = host
        self.port = port

    async def verify_voiceprint(self, user_id: str, device_id: str, feature_id: str,
                               group_id: str = None, audio_file: str = None, audio_size: int = 32000) -> dict:
        """发送验证请求到服务器

        Args:
            user_id: 用户ID
            device_id: 设备ID
            feature_id: 特征ID
            group_id: 组ID
            audio_file: 音频文件路径（可选）
            audio_size: 音频大小（仅当audio_file为None时使用）
        """
        try:
            logger.info(f"连接服务器 {self.host}:{self.port}...")
            reader, writer = await asyncio.open_connection(self.host, self.port)
            logger.info(f"已连接到服务器")

            # 加载或生成音频数据
            if audio_file and os.path.exists(audio_file):
                audio_data = self.load_audio_file(audio_file)
                if audio_data is None:
                    logger.error("无法加载音频文件，使用生成的测试数据")
                    audio_data = self.generate_test_audio(audio_size)
            else:
                logger.info(f"生成测试音频数据: {audio_size} bytes")
                audio_data = self.generate_test_audio(audio_size)

            audio_b64 = base64.b64encode(audio_data).decode('utf-8')

            # 构造验证请求
            request = {
                'user_id': user_id,
                'device_id': device_id,
                'feature_id': feature_id,
                'group_id': group_id,
                'audio': audio_b64
            }

            # 编码请求数据
            json_data = json.dumps(request, ensure_ascii=False).encode('utf-8')
            request_data = struct.pack('<III', 0x5650434D, 1, len(json_data)) + json_data  # 'VPCM'

            # 发送请求
            logger.info(f"发送请求: {len(request_data)} bytes")
            writer.write(request_data)
            await writer.drain()

            logger.info(f"验证请求: user_id={user_id}, group_id={group_id}")

            # 接收响应
            logger.info("等待服务器响应...")
            response_data = await asyncio.wait_for(reader.read(1024), timeout=30)
            logger.info(f"收到响应: {len(response_data)} bytes")

            # 解析响应
            if len(response_data) < 12:
                logger.error("响应太短")
                return {'success': False, 'error': '响应太短'}

            magic = struct.unpack('<I', response_data[:4])[0]
            version = struct.unpack('<I', response_data[4:8])[0]
            length = struct.unpack('<I', response_data[8:12])[0]

            if magic != 0x5650434D or version != 1:
                logger.error(f"无效的响应头: magic=0x{magic:08x}, version={version}")
                return {'success': False, 'error': '无效的响应头'}

            if len(response_data) < 12 + length:
                logger.error(f"响应数据不完整: {len(response_data)} < {12+length}")
                return {'success': False, 'error': '响应数据不完整'}

            response_json = response_data[12:12+length].decode('utf-8')
            response = json.loads(response_json)

            logger.info(f"响应: {response}")
            return response

        except asyncio.TimeoutError:
            logger.error("请求超时")
            return {'success': False, 'error': '请求超时'}
        except Exception as e:
            logger.error(f"请求失败: {e}")
            return {'success': False, 'error': str(e)}
        finally:
            if 'writer' in locals():
                writer.close()
                await writer.wait_closed()

    def load_audio_file(self, filename: str) -> bytes:
        """加载PCM音频文件"""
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

    def generate_test_audio(self, size: int = 32000) -> bytes:
        """生成测试音频数据"""
        import math
        data = bytearray()
        duration = size / 16000  # 16kHz采样率
        frequency = 440  # A4音符

        for i in range(size // 2):  # 16位采样
            t = i / 16000
            value = int(32767 * math.sin(2 * math.pi * frequency * t))
            data.extend(struct.pack('<h', value))

        return bytes(data)


async def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='声纹验证测试客户端')
    parser.add_argument('--host', default='127.0.0.1', help='服务器地址')
    parser.add_argument('--port', type=int, default=16666, help='服务器端口')
    parser.add_argument('--audio', help='音频文件路径')
    parser.add_argument('--user', default='test_user_001', help='用户ID')
    parser.add_argument('--device', default='test_device_001', help='设备ID')
    parser.add_argument('--group', default='voiceprint_OK37140248', help='组ID')
    parser.add_argument('--feature', default='vf_mi6sjhci_immvr0', help='特征ID')

    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("声纹验证功能测试")

    if args.audio:
        logger.info(f"使用音频文件: {args.audio}")
    else:
        logger.info("使用生成的测试音频")

    logger.info("=" * 60)

    client = VoiceprintTestClient(args.host, args.port)

    # 测试声纹验证
    logger.info("\n测试声纹验证...")
    result = await client.verify_voiceprint(
        user_id=args.user,
        device_id=args.device,
        group_id=args.group,
        feature_id=args.feature,
        audio_file=args.audio
    )

    if result.get('success'):
        score = result.get('score', 0)
        is_match = result.get('isMatch', score >= 0.6)
        logger.info(f"✓ 验证成功 - 分数: {score:.2f}, 匹配: {'是' if is_match else '否'}")
    else:
        logger.error(f"✗ 验证失败: {result.get('error', '未知错误')}")

    logger.info("\n测试完成！")


if __name__ == '__main__':
    asyncio.run(main())
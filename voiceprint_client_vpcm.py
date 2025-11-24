#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
声纹验证测试客户端 - VPCM协议版本
支持48包分包传输和QISENDEX优化模拟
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
import math

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 导入VPCM协议模块
from vpcm_protocol import (
    calculate_chunks, VPCMPacketBuilder, VPCMPacketParser,
    FIRST_AUDIO_SIZE, MIDDLE_AUDIO_SIZE, E27V_MAX_CHUNK_SIZE
)


class VPCMTestClient:
    """VPCM协议测试客户端"""

    def __init__(self, host='127.0.0.1', port=16777):
        self.host = host
        self.port = port
        self.packet_builder = VPCMPacketBuilder()
        self.packet_parser = VPCMPacketParser()

    def generate_test_audio(self, duration_seconds: float = 4.0) -> bytes:
        """生成测试音频数据（16kHz, 16-bit, 单声道）"""
        sample_rate = 16000
        samples = int(sample_rate * duration_seconds)
        frequency = 440  # A4音符

        data = bytearray()
        for i in range(samples):
            t = i / sample_rate
            value = int(32767 * math.sin(2 * math.pi * frequency * t))
            data.extend(struct.pack('<h', value))

        return bytes(data)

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

    async def send_audio_vpcm(self, user_id: int, device_id: str, feature_id: str,
                             group_id: str, audio_data: bytes) -> dict:
        """使用VPCM协议发送音频数据（48包分包传输）"""
        try:
            logger.info(f"连接服务器 {self.host}:{self.port}...")
            reader, writer = await asyncio.open_connection(self.host, self.port)
            logger.info(f"已连接到服务器")

            # 计算分包配置
            config = calculate_chunks(len(audio_data))
            logger.info(f"音频大小: {len(audio_data)} bytes")
            logger.info(f"分包配置: {config.total_chunks} 包, "
                       f"第一包: {config.first_chunk_audio} bytes, "
                       f"中间包: {config.middle_chunk_audio} bytes")

            # 准备用户信息（JSON格式）
            user_info = json.dumps({
                'device_id': device_id,
                'feature_id': feature_id,
                'group_id': group_id,
                'timestamp': int(time.time())
            })

            # 发送分包
            sent_chunks = 0
            for chunk_index in range(config.total_chunks):
                if chunk_index == 0:
                    # 第一个包（包含用户信息）
                    packet = self.packet_builder.create_first_chunk(
                        user_id=user_id,
                        user_info=user_info,
                        audio_data=audio_data,
                        config=config
                    )
                else:
                    # 计算当前包的音频数据偏移和大小
                    if chunk_index < config.total_chunks - 1:
                        # 中间包
                        offset = config.first_chunk_audio + (chunk_index - 1) * config.middle_chunk_audio
                        audio_size = config.middle_chunk_audio
                    else:
                        # 最后一个包
                        offset = config.first_chunk_audio + (chunk_index - 1) * config.middle_chunk_audio
                        audio_size = len(audio_data) - offset

                    packet = self.packet_builder.create_middle_chunk(
                        chunk_index=chunk_index,
                        audio_data=audio_data[offset:offset + audio_size],
                        audio_size=audio_size,
                        config=config
                    )

                # 发送数据包
                writer.write(packet)
                await writer.drain()
                sent_chunks += 1

                # 显示进度
                progress = (sent_chunks / config.total_chunks) * 100
                logger.info(f"发送进度: {progress:.1f}% ({sent_chunks}/{config.total_chunks} 包)")

                # 模拟QISENDEX优化（无延时连续发送）
                # 在真实E27V环境中，这里应该使用AT+QISENDEX命令

            logger.info(f"✓ 音频数据发送完成: {sent_chunks} 包")

            # 接收响应
            logger.info("等待服务器响应...")
            response_data = await asyncio.wait_for(reader.read(1024), timeout=30)
            logger.info(f"收到响应: {len(response_data)} bytes")

            # 解析响应
            if len(response_data) < 28:
                logger.error("响应太短")
                return {'success': False, 'error': '响应太短'}

            # 解析响应包
            header, payload = self.packet_parser.parse_packet(response_data)
            if not header:
                logger.error("解析响应包失败")
                return {'success': False, 'error': '解析响应包失败'}

            # 解析响应数据（JSON格式）
            try:
                response = json.loads(payload.decode('utf-8'))
                logger.info(f"验证结果: {response}")
                return response
            except Exception as e:
                logger.error(f"解析响应数据失败: {e}")
                return {'success': False, 'error': f'解析响应数据失败: {str(e)}'}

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

    async def test_large_audio(self, user_id: int, device_id: str, feature_id: str,
                              group_id: str, audio_file: str = None):
        """测试大音频文件传输（64KB，需要48包）"""
        # 生成或加载64KB音频数据
        if audio_file and os.path.exists(audio_file):
            audio_data = self.load_audio_file(audio_file)
            if not audio_data:
                logger.error("无法加载音频文件，使用生成的测试数据")
                audio_data = self.generate_test_audio(4.0)  # 4秒 = 64KB
        else:
            # 生成64KB音频数据（约4秒）
            audio_data = self.generate_test_audio(4.0)

        # 确保至少有足够的数据用于分包测试
        if len(audio_data) < 32000:
            logger.warning(f"音频数据较小: {len(audio_data)} bytes，可能无法充分测试分包功能")

        logger.info(f"开始VPCM协议测试")
        logger.info(f"音频大小: {len(audio_data)} bytes")
        logger.info(f"预计包数: {calculate_chunks(len(audio_data)).total_chunks}")

        # 发送音频
        start_time = time.time()
        result = await self.send_audio_vpcm(
            user_id=user_id,
            device_id=device_id,
            feature_id=feature_id,
            group_id=group_id,
            audio_data=audio_data
        )
        end_time = time.time()

        # 显示结果
        if result.get('success'):
            score = result.get('score', 0)
            is_match = result.get('isMatch', score >= 0.6)
            logger.info(f"✓ 验证成功!")
            logger.info(f"  传输时间: {end_time - start_time:.2f} 秒")
            logger.info(f"  分数: {score:.2f}")
            logger.info(f"  匹配: {'是' if is_match else '否'}")
        else:
            logger.error(f"✗ 验证失败: {result.get('error', '未知错误')}")
            logger.info(f"  传输时间: {end_time - start_time:.2f} 秒")


async def main():
    """主函数"""
    parser = argparse.ArgumentParser(description='VPCM声纹验证测试客户端')
    parser.add_argument('--host', default='127.0.0.1', help='服务器地址')
    parser.add_argument('--port', type=int, default=16777, help='服务器端口')
    parser.add_argument('--audio', help='音频文件路径（可选）')
    parser.add_argument('--user', type=int, default=12345, help='用户ID（整数）')
    parser.add_argument('--device', default='test_device_001', help='设备ID')
    parser.add_argument('--group', default='voiceprint_OK37140248', help='组ID')
    parser.add_argument('--feature', default='vf_mi9tj4y9_6yx0wr', help='特征ID')

    args = parser.parse_args()

    logger.info("=" * 60)
    logger.info("VPCM协议声纹验证功能测试")
    logger.info("支持48包分包传输和CRC32校验")

    if args.audio:
        logger.info(f"使用音频文件: {args.audio}")
    else:
        logger.info("使用生成的测试音频（64KB）")

    logger.info("=" * 60)

    client = VPCMTestClient(args.host, args.port)

    # 测试大音频文件传输
    logger.info("\n开始VPCM 48包传输测试...")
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
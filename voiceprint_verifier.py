#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
声纹验证模块
直接调用讯飞云API进行声纹验证
"""

import hashlib
import base64
import time
import hmac
import json
import aiohttp
from typing import Dict, Optional, Any
from audio_converter import get_converter
from logger_config import get_logger

logger = get_logger(__name__)

# 讯飞云配置
XFYUN_CONFIG = {
    'APP_ID': '2c4f91a4',
    'API_KEY': '6e273389f6e9f3621e4d091ef74e3d7f',
    'API_SECRET': 'NmZjOTM3OTVkZTM0Y2YyMmI3ZDdjNGUx',
    'HOST_URL': 'https://api.xf-yun.com/v1/private/s782b4996'
}


class VoiceprintVerifier:
    """声纹验证器，直接调用讯飞云API"""

    def __init__(self):
        self.app_id = XFYUN_CONFIG['APP_ID']
        self.api_key = XFYUN_CONFIG['API_KEY']
        self.api_secret = XFYUN_CONFIG['API_SECRET']
        self.host_url = XFYUN_CONFIG['HOST_URL']
        self.audio_converter = get_converter()

    def _generate_auth_signature(self, date: str) -> str:
        """生成讯飞云API鉴权签名"""
        # 构造签名字符串
        signature_origin = f"host: api.xf-yun.com\ndate: {date}\nPOST /v1/private/s782b4996 HTTP/1.1"

        # 使用HMAC-SHA256计算签名
        signature_sha = hmac.new(
            self.api_secret.encode('utf-8'),
            signature_origin.encode('utf-8'),
            hashlib.sha256
        ).digest()

        signature = base64.b64encode(signature_sha).decode('utf-8')

        # 构造authorization_origin
        authorization_origin = f'api_key="{self.api_key}", algorithm="hmac-sha256", ' \
                               f'headers="host date request-line", signature="{signature}"'

        # Base64编码得到最终的authorization
        authorization = base64.b64encode(authorization_origin.encode('utf-8')).decode('utf-8')

        return authorization

    def _convert_pcm_to_mp3_base64(self, pcm_data: bytes) -> str:
        """
        将PCM音频转换为MP3格式并返回base64
        """
        try:
            # 使用音频转换器进行转换
            return self.audio_converter.convert_pcm_to_mp3_base64(
                pcm_data=pcm_data,
                sample_rate=16000,  # 16kHz采样率
                channels=1,  # 单声道
                bit_depth=16  # 16位
            )
        except Exception as e:
            logger.error(f"音频转换失败: {e}")
            raise

    async def verify_voiceprint(self, user_id: str, device_id: str,
                              group_id: str, feature_id: str,
                              pcm_data: bytes) -> Dict[str, Any]:
        """验证声纹"""
        try:
            logger.info(f"验证声纹: user_id={user_id}, feature_id={feature_id}")

            # 生成鉴权信息
            date = time.strftime('%a, %d %b %Y %H:%M:%S GMT', time.gmtime())
            authorization = self._generate_auth_signature(date)

            # 转换音频格式
            audio_base64 = self._convert_pcm_to_mp3_base64(pcm_data)

            # 构造请求数据
            request_data = {
                "header": {
                    "app_id": self.app_id,
                    "status": 3  # 3表示最后一帧数据
                },
                "parameter": {
                    "s782b4996": {
                        "func": "searchScoreFea",
                        "groupId": group_id,
                        "dstFeatureId": feature_id,
                        "searchScoreFeaRes": {
                            "encoding": "utf8",
                            "compress": "raw",
                            "format": "json"
                        }
                    }
                },
                "payload": {
                    "resource": {
                        "encoding": "lame",
                        "sample_rate": 16000,
                        "channels": 1,
                        "bit_depth": 16,
                        "status": 3,
                        "audio": audio_base64
                    }
                }
            }

            # 设置请求参数和头部
            params = {
                'authorization': authorization,
                'host': 'api.xf-yun.com',
                'date': date
            }

            headers = {
                'Content-Type': 'application/json'
            }

            # 发送请求
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    self.host_url,
                    json=request_data,
                    params=params,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=30)
                ) as response:

                    response_text = await response.text()
                    logger.debug(f"API响应: {response_text}")

                    result = json.loads(response_text)

                    # 检查响应状态
                    if result.get('header', {}).get('code') != 0:
                        error_msg = result.get('header', {}).get('message', '验证失败')
                        logger.error(f"API返回错误: {error_msg}")
                        return {
                            'success': False,
                            'error': error_msg,
                            'code': result.get('header', {}).get('code')
                        }

                    # 解析声纹验证结果
                    payload_data = json.loads(
                        base64.b64decode(
                            result['payload']['searchScoreFeaRes']['text']
                        ).decode('utf-8')
                    )

                    score = payload_data.get('score', 0)
                    is_match = score >= 0.6

                    return {
                        'success': True,
                        'score': score,
                        'isMatch': is_match,
                        'message': '声纹验证成功' if is_match else '声纹验证失败',
                        'featureInfo': payload_data.get('featureInfo', '')
                    }

        except aiohttp.ClientError as e:
            logger.error(f"网络请求失败: {e}")
            return {
                'success': False,
                'error': f'网络请求失败: {str(e)}'
            }
        except json.JSONDecodeError as e:
            logger.error(f"解析响应失败: {e}")
            return {
                'success': False,
                'error': f'解析响应失败: {str(e)}'
            }
        except Exception as e:
            logger.error(f"验证异常: {e}")
            return {
                'success': False,
                'error': f'验证异常: {str(e)}'
            }
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
音频转换模块
将PCM音频数据转换为MP3格式
"""

import logging
import subprocess
import tempfile
import os
import base64
import sys
from typing import Optional
from logger_config import get_logger

logger = get_logger(__name__)


class AudioConverter:
    """音频转换器"""

    def __init__(self):
        # 获取项目根目录
        if getattr(sys, 'frozen', False):
            # 打包后的exe，exe在dist目录，项目根目录是dist的父目录
            project_root = os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
            # exe所在目录（dist目录）
            exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        else:
            # 开发环境，项目根目录是当前脚本所在目录
            project_root = os.path.dirname(os.path.abspath(__file__))
            exe_dir = project_root

        # 定义FFmpeg查找路径（按优先级）
        self.ffmpeg_paths = [
            # 1. 打包后的FFmpeg（与exe在同一目录dist）
            os.path.join(exe_dir, 'ffmpeg.exe'),

            # 2. 项目根目录下的ffmpeg.exe
            os.path.join(project_root, 'ffmpeg.exe'),

            # 3. 项目的ffmpeg目录
            os.path.join(
                project_root,
                'ffmpeg-master-latest-win64-gpl-shared',
                'bin',
                'ffmpeg.exe'
            ),

            # 4. 系统PATH中的ffmpeg
            'ffmpeg'
        ]

        # 过滤掉None值
        self.ffmpeg_paths = [p for p in self.ffmpeg_paths if p is not None]

        self.ffmpeg_path = None
        self.ffmpeg_available = self._check_ffmpeg()

        if self.ffmpeg_available:
            logger.info(f"找到ffmpeg: {self.ffmpeg_path}")
        else:
            logger.warning("未检测到ffmpeg，音频转换功能不可用")

    def _check_ffmpeg(self) -> bool:
        """检查ffmpeg是否可用"""
        for ffmpeg_path in self.ffmpeg_paths:
            try:
                logger.debug(f"尝试ffmpeg路径: {ffmpeg_path}")
                result = subprocess.run([ffmpeg_path, '-version'],
                                      capture_output=True, check=True, timeout=5)
                if result.returncode == 0:
                    self.ffmpeg_path = ffmpeg_path
                    logger.info(f"ffmpeg可用: {ffmpeg_path}")
                    return True
            except (subprocess.CalledProcessError, FileNotFoundError, subprocess.TimeoutExpired) as e:
                logger.debug(f"ffmpeg路径 {ffmpeg_path} 不可用: {e}")
                continue

        logger.warning("所有ffmpeg路径都不可用")
        return False

    def convert_pcm_to_mp3_base64(self, pcm_data: bytes,
                                  sample_rate: int = 16000,
                                  channels: int = 1,
                                  bit_depth: int = 16) -> str:
        """
        将PCM音频转换为MP3格式并返回base64编码

        Args:
            pcm_data: PCM音频数据
            sample_rate: 采样率
            channels: 声道数
            bit_depth: 位深度

        Returns:
            MP3格式的base64编码字符串

        Raises:
            RuntimeError: 当ffmpeg不可用时
        """
        if not self.ffmpeg_available:
            error_msg = "ffmpeg不可用，无法进行PCM到MP3转换"
            logger.error(error_msg)
            raise RuntimeError(error_msg)

        try:
            # 创建临时文件
            with tempfile.NamedTemporaryFile(suffix='.pcm', delete=False) as pcm_file:
                pcm_file.write(pcm_data)
                pcm_path = pcm_file.name

            with tempfile.NamedTemporaryFile(suffix='.mp3', delete=False) as mp3_file:
                mp3_path = mp3_file.name

            try:
                # 使用ffmpeg进行转换
                cmd = [
                    self.ffmpeg_path,
                    '-y',
                    '-f', 's16le',  # 输入格式：16位小端PCM
                    '-ar', str(sample_rate),  # 输入采样率
                    '-ac', str(channels),  # 输入声道数
                    '-i', pcm_path,  # 输入文件
                    mp3_path  # 输出文件（ffmpeg自动选择参数）
                ]

                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    check=True
                )

                # 读取MP3文件
                with open(mp3_path, 'rb') as f:
                    mp3_data = f.read()

                # 转换为base64
                mp3_base64 = base64.b64encode(mp3_data).decode('utf-8')

                logger.debug(f"转换成功: PCM {len(pcm_data)} bytes -> MP3 {len(mp3_data)} bytes")
                return mp3_base64

            finally:
                # 清理临时文件
                for temp_file in [pcm_path, mp3_path]:
                    try:
                        if os.path.exists(temp_file):
                            os.unlink(temp_file)
                    except OSError as e:
                        logger.error(f"删除临时文件失败 {temp_file}: {e}")

        except subprocess.CalledProcessError as e:
            error_msg = f"ffmpeg转换失败: {e.stderr}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)
        except Exception as e:
            error_msg = f"音频转换异常: {e}"
            logger.error(error_msg)
            raise RuntimeError(error_msg)


# 全局转换器实例（单例）
_converter = None

def get_converter() -> AudioConverter:
    """获取音频转换器实例（单例）"""
    global _converter
    if _converter is None:
        _converter = AudioConverter()
    return _converter
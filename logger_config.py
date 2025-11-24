#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日志配置模块
提供规范化的日志配置，支持生产环境
"""

import logging
import logging.handlers
import os
import sys
from typing import Optional
from datetime import datetime


def setup_logging(
    app_name: str = "voiceprint_verification_server",
    level: int = logging.DEBUG,
    max_bytes: int = 10 * 1024 * 1024,  # 10MB
    backup_count: int = 5,
    is_production: bool = False
) -> logging.Logger:
    """
    设置日志系统

    Args:
        app_name: 应用程序名称
        level: 日志级别
        max_bytes: 单个日志文件最大字节数
        backup_count: 保留的日志文件备份数
        is_production: 是否为生产环境

    Returns:
        配置好的logger实例
    """
    # 创建logs目录
    log_dir = os.path.join(os.getcwd(), 'logs')
    if not os.path.exists(log_dir):
        os.makedirs(log_dir, exist_ok=True)

    # 生成唯一的日志文件名（包含时间戳和PID）
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    pid = os.getpid()
    log_file = f"{app_name}_{timestamp}_{pid}.log"

    # 根据环境调整日志级别
    if is_production:
        level = logging.WARNING
    else:
        level = logging.INFO

    # 获取根logger
    logger = logging.getLogger()
    logger.setLevel(level)

    # 清除现有的handlers
    for handler in logger.handlers[:]:
        logger.removeHandler(handler)

    # 记录日志文件路径（仅在开发环境）
    log_path = os.path.join(log_dir, log_file)
    if not is_production:
        print(f"日志文件: {log_path}")

    # 定义日志格式
    # 生产环境简化格式，开发环境包含详细信息
    if is_production:
        file_formatter = logging.Formatter(
            fmt='%(asctime)s - %(levelname)s - [%(name)s] - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
    else:
        file_formatter = logging.Formatter(
            fmt='%(asctime)s.%(msecs)03d - %(name)s - %(levelname)s - '
           '[%(filename)s:%(lineno)d] - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

    # 控制台格式：生产环境更简洁
    if is_production:
        console_formatter = logging.Formatter('%(levelname)s - %(message)s')
    else:
        console_formatter = logging.Formatter(
            fmt='%(asctime)s - %(levelname)s - %(message)s',
            datefmt='%H:%M:%S'
        )

    # 1. 文件处理器（带轮转）
    file_handler = logging.handlers.RotatingFileHandler(
        filename=log_path,
        maxBytes=max_bytes,
        backupCount=backup_count,
        encoding='utf-8'
    )
    file_handler.setFormatter(file_formatter)
    file_handler.setLevel(level)

    # 2. 控制台处理器
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(console_formatter)
    # 生产环境下控制台只显示WARNING及以上级别
    console_handler.setLevel(logging.WARNING if is_production else level)

    # 添加handlers
    logger.addHandler(file_handler)
    logger.addHandler(console_handler)

    # 记录系统信息（仅在开发环境）
    if not is_production:
        logger.info(f"日志系统初始化完成 - 级别: {logging.getLevelName(level)}")
        logger.info(f"日志目录: {log_dir}")

    return logger


def get_logger(name: str) -> logging.Logger:
    """
    获取指定名称的logger

    Args:
        name: logger名称

    Returns:
        logger实例
    """
    return logging.getLogger(name)


# 兼容性：保持原有的配置方式
def configure_logging():
    """
    兼容性的日志配置函数
    """
    # 检查是否已在其他地方配置
    root_logger = logging.getLogger()
    if root_logger.handlers:
        return

    # 使用默认配置
    setup_logging()


# 日志装饰器（仅在开发环境启用）
def log_function_call(func):
    """
    日志装饰器，记录函数调用（仅在开发环境）
    """
    def wrapper(*args, **kwargs):
        # 检查是否为生产环境
        is_production = os.getenv('ENVIRONMENT', 'development').lower() == 'production'
        if is_production:
            # 生产环境不记录函数调用日志
            return func(*args, **kwargs)

        logger = get_logger(func.__module__)
        logger.debug(f"调用函数 {func.__name__}")
        try:
            result = func(*args, **kwargs)
            logger.debug(f"函数 {func.__name__} 执行成功")
            return result
        except Exception as e:
            logger.error(f"函数 {func.__name__} 执行失败: {e}", exc_info=True)
            raise
    return wrapper
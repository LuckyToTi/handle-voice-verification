# SVP 声纹验证服务器

## 概述

SVP（Simplified Voice Protocol）声纹验证服务器，使用简化协议实现高性能的声纹验证服务。相比 VPCM 协议，SVP 协议具有以下优势：

- **性能提升 20 倍** - 协议开销仅 28 字节（0.13%）
- **紧凑格式** - 单一头 + JSON 用户信息 + 音频数据
- **TCP 透传模式** - 减少网络传输开销
- **Windows 服务支持** - 支持开机自启动

> **历史说明**: 项目早期使用 VPCM 协议（支持分包传输），现已优化为 SVP 协议，大幅提升性能。VPCM 相关文件保留用于参考。

## 🚀 核心特性

- **VPCM协议**: 自定义二进制协议，支持48包（或更多）分包传输
- **大数据支持**: 突破HTTP 8KB限制，支持64KB音频数据传输
- **CRC32校验**: 确保数据传输完整性
- **并发处理**: 支持100+客户端并发连接
- **实时统计**: 传输速率、成功率、CRC错误率等监控

## 📋 系统架构

```
┌─────────────────┐    VPCM Protocol     ┌─────────────────┐    HTTP API     ┌──────────────┐
│   E27V 4G模块   │ ──────────────────→  │  TCP服务器      │ ─────────────→  │   讯飞云API  │
│                │  (48包分包传输)      │                │  (声纹验证)     │              │
│  64KB PCM音频   │                     │                │                │              │
└─────────────────┘                     └─────────────────┘                └──────────────┘
      │                                        │
      │                                  ┌─────┴─────┐
      │                                  │  本地组件  │
      └─────────────────────────────────→│           │
                                         │ 音频转换器 │
                                         │ (PCM→MP3) │
                                         │           │
                                         └───────────┘
```

### 技术栈
- **协议**: VPCM v1.0 (自定义二进制协议)
- **传输**: TCP (1460字节MSS优化)
- **音频格式**: PCM 16kHz, 16-bit, Mono → MP3 (ffmpeg)
- **验证引擎**: 讯飞云声纹验证API
- **并发模型**: asyncio (异步IO)

## 📁 核心组件

### VPCM协议组件
| 文件名 | 功能描述 |
|--------|----------|
| `voiceprint_verification_server_vpcm.py` | VPCM协议TCP服务器主程序 |
| `vpcm_protocol.py` | VPCM协议核心实现（打包/解包、分包/重组） |
| `voiceprint_verification_test_vpcm.py` | VPCM协议测试客户端 |

### 基础组件（复用）
| 文件名 | 功能描述 |
|--------|----------|
| `voiceprint_verifier.py` | 讯飞云API封装，声纹验证核心逻辑 |
| `audio_converter.py` | PCM到MP3音频格式转换 |
| `logger_config.py` | 日志配置，支持生产/开发环境 |

## 🔧 VPCM协议详解

### 协议概述
VPCM (Voice PCM Protocol) 是为E27V 4G模块设计的自定义二进制协议，用于传输大容量音频数据。

### 包结构设计

#### 1. 协议头部 (28字节)
```c
typedef struct __attribute__((packed)) {
    char magic[4];               // 协议标识: "VPCM"
    uint8_t version;             // 协议版本: 0x01
    uint8_t flags;               // 标志位
    uint16_t packet_type;        // 包类型: 0x0001(音频), 0x00FF(响应)
    uint32_t sequence;           // 包序号
    uint32_t total_size;         // 总数据大小
    uint32_t chunk_size;         // 当前块大小
    uint32_t chunk_index;        // 当前块索引
    uint32_t total_chunks;       // 总块数
} vpcm_packet_header_t;
```

#### 2. 首包格式 (用户信息包)
```
┌─────────────┬──────────────┬─────────────────┬──────────────┬─────────────┐
│  协议头     │   user_id    │   user_info     │  audio_data  │  CRC32校验  │
│   (28B)     │    (4B)      │    (255B)       │  (1172B)     │    (4B)     │
└─────────────┴──────────────┴─────────────────┴──────────────┴─────────────┘
                        总计: 1463字节
```

**user_info字段结构 (JSON格式, 最大255字节):**
```json
{
    "device_id": "device_12345",
    "group_id": "group_67890",
    "feature_id": "feature_ABCDEF",
    "model": "E27V",
    "version": "1.0",
    "timestamp": "2025-01-20T12:00:00Z"
}
```

#### 3. 中间包格式
```
┌─────────────┬──────────────┬─────────────┐
│  协议头     │  audio_data  │  CRC32校验  │
│   (28B)     │  (1428B)     │    (4B)     │
└─────────────┴──────────────┴─────────────┘
              总计: 1460字节 (符合E27V MSS限制)
```

#### 4. 响应包格式
```
┌─────────────┬──────────────┬─────────────┐
│  协议头     │  JSON响应    │  CRC32校验  │
│   (28B)     │ (变长)       │    (4B)     │
└─────────────┴──────────────┴─────────────┘
```

**响应JSON结构:**
```json
{
    "success": true,
    "message": "声纹验证成功",
    "score": 0.85,
    "isMatch": true,
    "timestamp": "2025-01-20T12:00:00Z"
}
```

### 分包传输参数

| 参数 | 值 | 说明 |
|------|----|----- |
| E27V_MAX_CHUNK_SIZE | 1460 | E27V TCP MSS限制 |
| VPCM_HEADER_SIZE | 28 | VPCM包头大小 |
| VPCM_USER_INFO_SIZE | 259 | user_id(4) + user_info(255) |
| VPCM_CRC32_SIZE | 4 | CRC32校验码 |
| FIRST_AUDIO_SIZE | 1172 | 首包音频数据大小 |
| MIDDLE_AUDIO_SIZE | 1428 | 中间包音频数据大小 |
| 最大支持包数 | 48+ | 理论无限制，实际测试277包成功 |

### 包类型定义

| 常量 | 值 | 说明 |
|------|----|----- |
| PACKET_TYPE_AUDIO_DATA | 0x0001 | 音频数据包 |
| PACKET_TYPE_AUDIO_END | 0x0002 | 音频传输结束 |
| PACKET_TYPE_RESPONSE | 0x00FF | 服务器响应包 |

### 标志位定义

| 常量 | 值 | 说明 |
|------|----|----- |
| FLAG_FIRST_CHUNK | 0x01 | 第一个包 |
| FLAG_LAST_CHUNK | 0x02 | 最后一个包 |
| FLAG_COMPRESSED | 0x04 | 压缩标志 |
| FLAG_ENCRYPTED | 0x08 | 加密标志 |

## 🚀 快速开始

### 1. 环境准备

```bash
# Python依赖
pip install aiohttp asyncio

# 配置讯飞云API密钥
# 编辑 voiceprint_verifier.py
```

### 2. 配置API密钥

在 `voiceprint_verifier.py` 中配置：

```python
XFYUN_CONFIG = {
    'APP_ID': 'YOUR_APP_ID',
    'API_KEY': 'YOUR_API_KEY',
    'API_SECRET': 'YOUR_API_SECRET',
    'HOST_URL': 'https://api.xf-yun.com/v1/private/s782b4996'
}
```

### 3. 启动VPCM服务器

```bash
# 开发环境（详细日志）
python voiceprint_verification_server_vpcm.py

# 生产环境（简洁日志）
set ENVIRONMENT=production
python voiceprint_verification_server_vpcm.py
```

**服务器启动示例:**
```
INFO - VPCM TCP服务器启动成功 - 监听 0.0.0.0:16666
INFO - 服务器配置: 最大包大小=500KB, 超时=30s, 最大客户端=100
```

### 4. 测试验证

#### 使用测试客户端
```bash
# 使用默认测试音频（4秒，64KB）
python voiceprint_verification_test_vpcm.py --port 16666

# 使用真实PCM音频文件
python voiceprint_verification_test_vpcm.py --audio test.pcm --port 16666
```

**测试示例输出:**
```
============================================================
VPCM协议声纹验证功能测试
支持48包分包传输和CRC32校验
============================================================
音频大小: 395136 bytes
预计包数: 277
分包配置: 277 包, 第一包: 1172 bytes, 中间包: 1428 bytes
发送进度: 100.0% (277/277 包)
响应: {"success": true, "score": 0.85, "isMatch": true, ...}
传输统计: 395.1KB in 2.34s (169.1 KB/s)
```

## 📊 性能指标

| 指标 | 数值 | 说明 |
|------|------|----- |
| 单个音频处理时间 | < 3秒 | 包含网络传输和API调用 |
| 并发连接数 | 100+ | 异步IO模型 |
| 内存占用 | < 50MB | 基础运行 |
| 传输速率 | 150-200 KB/s | 实际测试值 |
| CRC错误率 | < 0.1% | 网络环境良好时 |
| 包丢失恢复 | 自动重传 | TCP层面保证 |

## 🔧 故障排查

### 常见问题

#### 1. **端口被占用**
```bash
# 错误: [WinError 10048] address already in use
# 解决: 更换端口或杀死占用进程
python voiceprint_verification_server_vpcm.py --port 16999
```

#### 2. **CRC32校验失败**
```
ERROR - CRC32校验失败: received=0x..., calculated=0x...
```
**原因**: 网络传输错误
**解决**:
- 检查网络稳定性
- 确认分包大小不超过1460字节
- 验证CRC32计算实现

#### 3. **数据包不完整**
```
WARNING - 数据包不完整: 118 < 122
```
**原因**: 响应包缺少CRC32
**解决**: 确保create_response方法包含CRC32计算

#### 4. **JSON解析失败**
```
ERROR - JSON解析失败: Unterminated string
```
**原因**: user_info字段被截断
**解决**: 确保user_info不超过255字节

### 调试技巧

#### 1. 启用详细日志
```bash
set ENVIRONMENT=development
python voiceprint_verification_server_vpcm.py
```

#### 2. 查看传输统计
服务器会定期输出统计信息：
```
============================================================
服务器运行统计
运行时间: 3600s
总连接数: 150
活跃连接: 5
总包数: 41,250
音频数据: 15.7MB
CRC错误: 0
成功率: 99.8%
平均速率: 4.4 KB/s
============================================================
```

## 📂 目录结构

```
handleVoiceVerification/
├── voiceprint_verification_server_vpcm.py    # VPCM协议TCP服务器
├── vpcm_protocol.py                         # VPCM协议核心实现
├── voiceprint_verification_test_vpcm.py     # VPCM测试客户端
├── voiceprint_verifier.py                   # 讯飞云API封装
├── audio_converter.py                       # 音频转换
├── logger_config.py                         # 日志配置
├── README.md                               # 本文档
├── logs/                                   # 日志目录
│   └── voiceprint_vpcm_server_*.log
├── ffmpeg-master-latest-win64-gpl-shared/   # ffmpeg二进制
└── test.pcm                                # 测试音频文件
```

---

**注意**: VPCM协议是专为E27V 4G模块优化的自定义协议，如需适配其他模块，请调整MSS限制参数。
#!/bin/bash
# 兴享智家老人看护智能体 - 开发环境配置脚本
# 适用于 Ubuntu 22.04.3

set -e  # 遇到错误立即退出

echo "================================"
echo "兴享智家 - 开发环境配置"
echo "================================"
echo ""

# 检查是否为root用户
if [ "$EUID" -ne 0 ]; then
    echo "请使用 sudo 运行此脚本"
    echo "命令: sudo bash setup_environment.sh"
    exit 1
fi

# 1. 更新系统包索引
echo "📦 [1/7] 更新系统包索引..."
apt update

# 2. 安装Maven
echo "📦 [2/7] 安装Apache Maven..."
apt install -y maven

# 3. 安装SQLite
echo "📦 [3/7] 安装SQLite..."
apt install -y sqlite3

# 4. 安装FFmpeg（用于音视频处理）
echo "📦 [4/7] 安装FFmpeg..."
apt install -y ffmpeg

# 5. 安装PortAudio音频库（用于Python语音处理）
echo "📦 [5/7] 安装PortAudio开发库..."
apt install -y libportaudio2 libportaudiocpp0 portaudio19-dev

# 6. 安装其他系统依赖
echo "📦 [6/7] 安装其他系统依赖..."
apt install -y build-essential python3-dev python3-venv

# 7. 验证安装
echo ""
echo "================================"
echo "✅ 安装完成！验证版本信息："
echo "================================"
echo "Java版本："
java -version
echo ""
echo "Maven版本："
mvn -version
echo ""
echo "Python版本："
python3 --version
echo ""
echo "SQLite版本："
sqlite3 --version
echo ""
echo "FFmpeg版本："
ffmpeg -version | head -n 1
echo ""
echo "================================"
echo "🎉 系统依赖安装完成！"
echo "================================"
echo ""
echo "下一步："
echo "1. 创建Python虚拟环境"
echo "2. 安装Python依赖"
echo "3. 配置Java和Python服务"
echo ""
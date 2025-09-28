#!/bin/bash

# Dify项目启动脚本
# 此脚本将按照指定顺序启动Dify项目的各个组件

echo "正在启动Dify项目..."

# 1. 进入docker目录并配置中间件
echo "步骤1: 配置Docker中间件..."
cd docker
if [ -f "middleware.env.example" ] && [ ! -f "middleware.env" ]; then
    cp middleware.env.example middleware.env
    echo "已创建middleware.env配置文件"
else
    echo "middleware.env已存在或middleware.env.example不存在，跳过复制"
fi

# 2. 启动Docker中间件服务
echo "步骤2: 启动Docker中间件服务..."
docker-compose -f docker-compose.middleware.yaml up -d

# 3. 进入web目录并启动前端服务
echo "步骤3: 启动前端服务..."
cd ../web
pnpm start &
WEB_PID=$!
echo "前端服务已启动，PID: $WEB_PID"

# 4. 进入api目录并启动Celery工作进程
echo "步骤4: 启动Celery工作进程..."
cd ../api
source .venv/bin/activate
uv run celery -A app.celery worker -P gevent -c 1 --loglevel INFO -Q dataset,generation,mail,ops_trace &
CELERY_PID=$!
echo "Celery工作进程已启动，PID: $CELERY_PID"

# 5. 启动Flask API服务
echo "步骤5: 启动Flask API服务..."
uv run flask run --host 0.0.0.0 --port=5001 --debug &
FLASK_PID=$!
echo "Flask API服务已启动，PID: $FLASK_PID"

echo ""
echo "所有服务已启动:"
echo "- Docker中间件服务: 已在后台运行"
echo "- 前端服务: PID $WEB_PID"
echo "- Celery工作进程: PID $CELERY_PID"
echo "- Flask API服务: PID $FLASK_PID"
echo ""
echo "如需停止服务，请运行以下命令:"
echo "kill $WEB_PID $CELERY_PID $FLASK_PID"
echo "cd docker && docker-compose -f docker-compose.middleware.yaml down"

# 等待用户输入以停止服务
echo ""
echo "按Ctrl+C停止所有服务..."
trap 'echo "正在停止服务..."; kill $WEB_PID $CELERY_PID $FLASK_PID 2>/dev/null; cd docker && docker-compose -f docker-compose.middleware.yaml down; exit 0' INT
wait
1.数据库中已有用户3325127454@qq.com  密码 wangran1998
3.使用中文回答
4.项目需要使用虚拟环境 cd /root/dify/api && source .venv/bin/activate
5.使用playwright的mcp工具查看网页
<!-- 6.dify的api文档为https://docs.dify.ai/api-reference/datasets/get-knowledge-base-list -->
6.启动命令
cd docker
cp middleware.env.example middleware.env
docker-compose -f docker-compose.middleware.yaml up -d  --profile weaviate up -d
cd web
pnpm start
cd api
uv run celery -A app.celery worker -P gevent -c 1 --loglevel INFO -Q dataset,generation,mail,ops_trace
cd api
uv run flask run --host 0.0.0.0 --port=5001 --debug
9.使用文件系统工具而不是命令行查看文件
10.不要修改dify代码库的代码
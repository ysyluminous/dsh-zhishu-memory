# 智枢记忆 · Python 服务（MCP + REST + 控制台接口）
#
# 只装运行依赖，不装编译链：psycopg 用二进制轮子。
# 状态全在 PG 和挂载卷里，容器本身随时可删。
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    TZ=Asia/Shanghai

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 运行所需：服务本体 + 一次性迁移/体检脚本
COPY app/ ./app/
COPY tools/ ./tools/
COPY migrations/ ./migrations/
COPY run.py ./

# 文件型存储（compose 里 bind mount 到宿主）
RUN mkdir -p /data /root/.dsh/zhishu-memory/logs

EXPOSE 41012

# 库不通时 /health 会回 ok=false，同样算不健康：别让编排把「进程活着」当成「能用」
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys,json; r=urllib.request.urlopen('http://127.0.0.1:41012/health',timeout=4); sys.exit(0 if json.loads(r.read()).get('ok') else 1)"

CMD ["python", "-u", "run.py"]

# music3 运行时镜像：Python 3.11 + ffmpeg + requests/musicdl
# 代码通过 -v /opt/music3/app:/app 挂载，镜像只提供运行时，改代码只需重启容器。
FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONIOENCODING=utf-8 \
    TQDM_DISABLE=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates curl \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir -i https://pypi.tuna.tsinghua.edu.cn/simple \
      "requests>=2.28" "musicdl==2.13.6"

WORKDIR /app
EXPOSE 8421

# MUSIC3_HOST/MUSIC3_PORT 由 docker run -e 注入；默认容器内对外监听
ENV MUSIC3_HOST=0.0.0.0 \
    MUSIC3_PORT=8421 \
    MUSIC3_ROOT=/data/music \
    MUSICDL_SRC=/app/musicdl-master/src

CMD ["python", "-X", "utf8", "run.py", "web"]
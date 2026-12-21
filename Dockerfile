# syntax=docker/dockerfile:1

# 1. Python-зависимости: отдельный слой, пересобирается только при смене requirements.txt.
FROM python:3.12-slim-bookworm AS python-deps

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /src
COPY requirements.txt ./

RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-compile -r requirements.txt \
 && /opt/venv/bin/python -c "\
import pathlib, shutil, sysconfig; \
site = pathlib.Path(sysconfig.get_paths()['purelib']); \
[shutil.rmtree(p) for pattern in ('pip', 'pip-*', 'setuptools', 'setuptools-*', 'wheel', 'wheel-*') \
 for p in site.glob(pattern) if p.is_dir()]"

# 2. Минимальный ffmpeg: только три входных формата, которые выдаёт ymd,
#    и один выходной кодек (libmp3lame). Остальное отключено --disable-everything.
FROM debian:bookworm-slim AS ffmpeg-builder

ARG FFMPEG_VERSION=6.1.2

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      build-essential \
      ca-certificates \
      libmp3lame-dev \
      nasm \
      pkg-config \
      wget \
      xz-utils \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /src
RUN wget -qO - "https://ffmpeg.org/releases/ffmpeg-${FFMPEG_VERSION}.tar.xz" \
  | tar -xJ --strip-components=1 \
 && ./configure \
      --disable-autodetect \
      --disable-everything \
      --disable-doc \
      --disable-debug \
      --enable-small \
      --enable-protocol=file \
      --enable-demuxer=mov,mp3,flac \
      --enable-muxer=mp3 \
      --enable-decoder=aac,flac,mp3,mjpeg,png \
      --enable-parser=aac,flac,mpegaudio,mjpeg,png \
      --enable-encoder=libmp3lame \
      --enable-libmp3lame \
      --enable-avfilter \
      --enable-filter=aresample \
      --enable-swresample \
 && make -j"$(nproc)" \
 && make install \
 && mkdir /ffmpeg-bundle \
 && cp /usr/local/bin/ffmpeg /ffmpeg-bundle/ \
 && ldd /usr/local/bin/ffmpeg \
    | awk '/=> \// {print $3} /^\t\// {print $1}' \
    | grep -v 'ld-linux' \
    | sort -u \
    | while read -r lib; do cp -L "$lib" /ffmpeg-bundle/; done

# 3. Финальный образ: venv, код и компактный ffmpeg. Ни компилятора, ни apt-кэша нет.
FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    LD_LIBRARY_PATH=/opt/ffmpeg/lib \
    DOWNLOAD_DIR=/downloads \
    DATA_DIR=/data

WORKDIR /app

COPY --from=python-deps /opt/venv /opt/venv
COPY --from=ffmpeg-builder /ffmpeg-bundle/ffmpeg /usr/local/bin/ffmpeg
COPY --from=ffmpeg-builder /ffmpeg-bundle/ /opt/ffmpeg/lib/
COPY app ./app

RUN mkdir -p /downloads /data

EXPOSE 8008

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8008"]

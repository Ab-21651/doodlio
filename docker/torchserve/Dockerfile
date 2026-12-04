# Not yet built when this was written (no Docker daemon in the cloud sandbox). Derived from Meta's
# AnimatedDrawings/torchserve/Dockerfile (MIT, Copyright (c) Meta Platforms, Inc.), with two
# deliberate changes:
#   * only the POSE ESTIMATOR is served (Doodlio's manual framing replaces Meta's detector);
#   * the 375 MB model is NOT downloaded during the build. Run scripts/fetch_pose_model.sh
#     yourself and the compose file mounts ./models into the container.
# Meta's pins are kept (python 3.8.13, torch 2.0.0, mmdet 2.27.0, mmcv-full 1.7.0,
# mmpose 0.29.0): they are what the .mar archive was built against.
FROM continuumio/miniconda3:24.1.2-0

# The base image is Debian 11 (bullseye), whose live mirrors no longer carry its security
# updates (apt fails with 404). Point apt at Debian's archive; the base image stays unchanged.
RUN sed -i -e '/bullseye-updates/d' \
      -e 's|http://deb.debian.org/debian-security|http://archive.debian.org/debian-security|g' \
      -e 's|http://deb.debian.org/debian|http://archive.debian.org/debian|g' /etc/apt/sources.list && \
    echo 'Acquire::Check-Valid-Until "false";' > /etc/apt/apt.conf.d/99archive && \
    mkdir -p /usr/share/man/man1 && \
    apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
      ca-certificates curl default-jre git gcc build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN conda install python=3.8.13 -y

# CPU build (build arg TORCH_VARIANT=cpu, default). Same pinned versions, only the +cpu wheels:
# about 3-4 GB instead of 6-9 GB, and it runs on any machine. A CUDA build needs a working
# NVIDIA driver plus the NVIDIA container toolkit on the host.
ARG TORCH_VARIANT=cpu
RUN pip install torch==2.0.0+${TORCH_VARIANT} torchvision==0.15.1+${TORCH_VARIANT} \
      --index-url https://download.pytorch.org/whl/${TORCH_VARIANT}
# mmcv-full 1.7.0 is REQUIRED: mmpose 0.29.0 asserts mmcv<=1.7.0 and the workers die on 1.7.1+
# ("MMCV==1.7.2 is used but incompatible"; seen when this was tried). openmmlab publishes no prebuilt
# CPU wheel for 1.7.0 + torch 2.0.0, so pip compiles it (CPU ops only). MAX_JOBS caps the parallel
# compile jobs so a laptop stays usable and does not run out of RAM.
ARG MMCV_VERSION=1.7.0
ARG MAX_JOBS=3
RUN pip install openmim ninja && \
    MAX_JOBS=${MAX_JOBS} MMCV_WITH_OPS=1 pip install mmcv-full==${MMCV_VERSION} \
      -f https://download.openmmlab.com/mmcv/dist/${TORCH_VARIANT}/torch2.0.0/index.html
RUN pip install mmdet==2.27.0 && \
    pip install torchserve

# bugfix for xtcocoapi, an mmpose dependency (as in Meta's Dockerfile)
RUN git clone https://github.com/jin-s13/xtcocoapi.git /xtcocoapi && \
    cd /xtcocoapi && pip install -r requirements.txt && python setup.py install
RUN pip install mmpose==0.29.0 && \
    pip install torchvision==0.15.1 && \
    pip install numpy==1.24.4

RUN mkdir -p /home/torchserve/model-store
COPY config.properties /home/torchserve/config.properties

CMD ["/bin/sh", "-c", "/opt/conda/bin/torchserve --start --disable-token-auth --ts-config /home/torchserve/config.properties && sleep infinity"]

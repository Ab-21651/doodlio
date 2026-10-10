# UNTESTED in the Doodlio sandbox (no Docker daemon there). Derived from Meta's
# AnimatedDrawings/torchserve/Dockerfile (MIT, Copyright (c) Meta Platforms, Inc.), with two
# deliberate changes:
#   * only the POSE ESTIMATOR is served (Doodlio's manual framing replaces Meta's detector);
#   * the 375 MB model is NOT downloaded during the build. Run scripts/fetch_pose_model.sh
#     yourself and the compose file mounts ./models into the container.
# Meta's pins are kept exactly (python 3.8.13, torch 2.0.0, mmcv-full 1.7.0, mmdet 2.27.0,
# mmpose 0.29.0): they are what the .mar archive was built against.
FROM continuumio/miniconda3:24.1.2-0

RUN mkdir -p /usr/share/man/man1 && \
    apt-get update && \
    DEBIAN_FRONTEND=noninteractive apt-get install --no-install-recommends -y \
      ca-certificates curl default-jre git gcc build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN conda install python=3.8.13 -y

RUN pip install openmim && \
    pip install torch==2.0.0 && \
    mim install mmcv-full==1.7.0 && \
    pip install mmdet==2.27.0 && \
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

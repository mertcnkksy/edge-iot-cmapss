FROM apache/spark:4.0.1-python3

USER root

ARG HOST_UID=1000
ARG HOST_GID=1000

RUN if ! getent group "${HOST_GID}" >/dev/null; then \
        groupadd --gid "${HOST_GID}" edgeiot; \
    fi && \
    if ! getent passwd "${HOST_UID}" >/dev/null; then \
        useradd --uid "${HOST_UID}" \
                --gid "${HOST_GID}" \
                --home-dir /home/edgeiot \
                --create-home \
                --shell /bin/bash \
                edgeiot; \
    fi && \
    mkdir -p /home/edgeiot/.ivy2 /app && \
    chown -R "${HOST_UID}:${HOST_GID}" /home/edgeiot /app

ENV HOME=/home/edgeiot
ENV SPARK_USER=edgeiot
ENV HADOOP_USER_NAME=edgeiot
ENV JAVA_TOOL_OPTIONS="-Duser.home=/home/edgeiot"

USER ${HOST_UID}:${HOST_GID}

WORKDIR /app

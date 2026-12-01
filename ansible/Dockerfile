FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates gnupg lsb-release \
    && curl -fsSL https://dl.k8s.io/release/$(curl -L -s https://dl.k8s.io/release/stable.txt)/bin/linux/amd64/kubectl -o /usr/local/bin/kubectl \
    && chmod +x /usr/local/bin/kubectl \
    && pip install --no-cache-dir ansible-core \
    && apt-get clean && rm -rf /var/lib/apt/lists/*

# Docker CLI static binary so the runner can talk to the host Docker socket
RUN curl -fsSL https://download.docker.com/linux/static/stable/x86_64/docker-27.5.1.tgz \
    | tar -xz --strip-components=1 -C /usr/local/bin docker/docker

WORKDIR /workspace/ansible
ENTRYPOINT ["ansible-playbook"]
CMD ["site.yml"]

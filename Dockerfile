# syntax=docker/dockerfile:1
# Frappe + ODA Marketing in one image. Every service in compose.yaml runs this image.
#   docker compose build

# A Frappe release tag. pyproject.toml needs 16.68.0 or later, below 17.
ARG FRAPPE_VERSION=v16.68.0

FROM frappe/build:${FRAPPE_VERSION} AS builder
ARG FRAPPE_VERSION
USER frappe
WORKDIR /home/frappe

# Separate layer, so a change to the app does not reinstall Frappe.
RUN bench init \
      --frappe-branch="${FRAPPE_VERSION}" \
      --no-procfile --no-backups --skip-redis-config-generation \
      frappe-bench \
    && find frappe-bench/apps -mindepth 2 -maxdepth 2 -name .git -exec rm -rf {} +

WORKDIR /home/frappe/frappe-bench
# Python packages, reinstalled only when pyproject.toml changes.
COPY --chown=frappe:0 pyproject.toml /tmp/app/
RUN env/bin/python -c "import tomllib; print(*tomllib.load(open('/tmp/app/pyproject.toml', 'rb'))['project']['dependencies'], sep='\\n')" > /tmp/app/requirements.txt \
    && bench pip install --no-cache-dir -r /tmp/app/requirements.txt

COPY --chown=frappe:0 . apps/oda_marketing
RUN printf 'frappe\noda_marketing\n' > sites/apps.txt \
    && echo '{}' > sites/common_site_config.json \
    && bench pip install --no-cache-dir --no-deps -e apps/oda_marketing \
    && bench build --app oda_marketing \
    # "sites" is a volume. Keep the built assets outside it, so a new image always brings its own.
    && mv sites/assets assets \
    && ln -s /home/frappe/frappe-bench/assets sites/assets

FROM frappe/base:${FRAPPE_VERSION}
USER frappe
# Created here so that it belongs to frappe, not root
RUN mkdir -p /home/frappe/frappe-bench/apps
WORKDIR /home/frappe/frappe-bench
# Largest and least often changed first: a new app version then pushes and pulls only the last layers.
COPY --from=builder --chown=frappe:0 /home/frappe/frappe-bench/apps/frappe apps/frappe
COPY --from=builder --chown=frappe:0 /home/frappe/frappe-bench/env env
COPY --from=builder --chown=frappe:0 /home/frappe/frappe-bench/config config
COPY --from=builder --chown=frappe:0 /home/frappe/frappe-bench/logs logs
COPY --from=builder --chown=frappe:0 /home/frappe/frappe-bench/assets assets
COPY --from=builder --chown=frappe:0 /home/frappe/frappe-bench/sites sites
COPY --from=builder --chown=frappe:0 /home/frappe/frappe-bench/apps/oda_marketing apps/oda_marketing
VOLUME ["/home/frappe/frappe-bench/sites", "/home/frappe/frappe-bench/logs"]

ENV GUNICORN_WORKERS=2 GUNICORN_THREADS=4 GUNICORN_TIMEOUT=120
EXPOSE 8000
CMD ["bash", "-c", "exec env/bin/gunicorn --chdir=sites --bind=0.0.0.0:8000 --worker-class=gthread --worker-tmp-dir=/dev/shm --workers=$GUNICORN_WORKERS --threads=$GUNICORN_THREADS --timeout=$GUNICORN_TIMEOUT --preload frappe.app:application"]

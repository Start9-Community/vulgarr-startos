FROM ghcr.io/dpresti/vulgarr:2.8.1@sha256:4b238ab3daf810d281e4fc0b318c62efc235aa5ac3d908b2ab676c8640daaece AS upstream

FROM upstream AS patched
RUN apt-get update && apt-get install -y --no-install-recommends patch
COPY patches /patches
RUN set -e; for p in /patches/*.patch; do \
      patch -d /app -p1 --fuzz=0 --no-backup-if-mismatch < "$p"; \
    done
# The versions app/templates/base.html names; see patches/0007-serve-web-assets-locally.patch.
ADD --checksum=sha256:491955cd1810747d7d7b9ccb936400afb760e06d25d53e4572b64b6563b2784e \
    https://unpkg.com/htmx.org@2.0.3/dist/htmx.min.js \
    /app/app/static/vendor/htmx.min.js
ADD --checksum=sha256:40d8d8fdbd0dc3401cecfc069065e20268a38f58662ef64d648c7905d5033deb \
    https://cdn.jsdelivr.net/npm/@tabler/icons-webfont@3.46.0/dist/tabler-icons.min.css \
    /app/app/static/vendor/tabler-icons/tabler-icons.min.css
ADD --checksum=sha256:c9df3377cc2f7b2196c57a240ff01bad34d7039abbaf7380fcfb21f6d7d8eee7 \
    https://cdn.jsdelivr.net/npm/@tabler/icons-webfont@3.46.0/dist/fonts/tabler-icons.woff2 \
    /app/app/static/vendor/tabler-icons/fonts/tabler-icons.woff2
RUN chmod -R a+rX /app/app/static/vendor

FROM upstream
COPY --from=patched /app/app /app/app
COPY image/startos_setup.py image/clean_subs.py /app/
# SPF_MEDIA_ROOT only shapes the folder names under /data/backups.
ENV SPF_MEDIA_ROOT=/mnt \
    SPF_CLEAN_TRACK_LANGUAGE=vol \
    SPF_CLEAN_TRACK_LANGUAGE_FORCED=true

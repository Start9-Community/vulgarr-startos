# Updating the upstream version

Vulgarr comes from its published image, `ghcr.io/dpresti/vulgarr`, with the files in `patches/`
applied and two web assets added.

## Determining the upstream version

- **Vulgarr:** `gh release view -R dpresti/vulgarr --json tagName -q .tagName`. The current pin is
  the first `FROM` line of `Dockerfile`.
- **htmx and Tabler Icons:** the versions `app/templates/base.html` names at that release. The
  current pins are the `ADD` lines of `Dockerfile`.

## Applying the bump

1. Set the first `FROM` line of `Dockerfile` to `ghcr.io/dpresti/vulgarr:<version>@sha256:<digest>`:
   the release tag without its `v`, and the image index digest that
   `docker buildx imagetools inspect ghcr.io/dpresti/vulgarr:<version>` prints first.
2. If `base.html` names other versions of htmx or Tabler Icons, change the `ADD` URLs and their
   SHA-256 sums to match.
3. The image build fails when a patch no longer applies. Drop the patch if the condition at its top
   is met; otherwise regenerate it against the new source.
4. Check that these still hold in Vulgarr's source: the settings `startos/main.ts` and
   `image/startos_setup.py` write, the functions `image/startos_setup.py` imports, the tables
   `image/clean_subs.py` reads, the matching rules it mirrors from `app/subtitles/matcher.py`, and
   the unauthenticated `/static/favicon.svg` the health check loads.
5. Decide for each new folder under `/data` whether `startos/backups.ts` leaves it out.
6. If upstream now publishes an arm64 image, add `aarch64` to `arch` in `startos/manifest/index.ts`
   and `arm` to `ARCHES` in `Makefile`.

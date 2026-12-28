ARCHES := x86
# overrides to s9pk.mk must precede the include statement
TS_CHECK := npx tsc --noEmit && python3 -B -m unittest discover -s tests/clean_subs
include node_modules/@start9labs/start-sdk/s9pk.mk

javascript/index.js: image/clean_subs.py $(wildcard tests/clean_subs/*.py)

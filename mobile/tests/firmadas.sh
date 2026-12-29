# Trae a dist/ las APK firmadas: de la rama temporal «apk» o, si ya no existe, de la publicación.
set -eu
mkdir -p dist mobile/build
if git fetch -q --depth 1 origin apk 2>/dev/null; then git archive FETCH_HEAD | tar -x -C dist; else gh release download "$RELEASE" -D dist --clobber -p '*.apk' -p SHA256SUMS.txt; fi
cd dist
if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS.txt; else shasum -a 256 -c SHA256SUMS.txt; fi

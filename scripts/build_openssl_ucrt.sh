#!/usr/bin/env bash
# Build Windows x64 UCRT static OpenSSL for the Haedus host's --openssl-root.
#
# Inputs (environment):
#   OPENSSL_VERSION  e.g. 3.5.8
#   LLVM_BIN         llvm-mingw UCRT bin directory (x86_64-w64-mingw32-clang, llvm-ar, ...)
#   OUT              output directory (default: dist)
#
# The host maps the native runtime manually and links OpenSSL statically, so this build:
#   - no-shared no-pinshared : static archives only; the host owns the runtime lifetime.
#   - -femulated-tls         : the native-runtime TLS gate rejects static TLS; libc++/CRT and this
#                              archive must use emulated TLS.
#   - no-asm                 : avoids the perlasm SEH handlers the manual-map loader cannot accept,
#                              so no upstream assembly fix is needed (pure C crypto, slower).
#   - no CFG                 : llvm-mingw does not emit CFG; keep it off for the manual-map loader.
set -euo pipefail

OPENSSL_VERSION="${OPENSSL_VERSION:?set OPENSSL_VERSION, e.g. 3.5.8}"
LLVM_BIN="${LLVM_BIN:?set LLVM_BIN to the llvm-mingw UCRT bin directory}"
OUT="${OUT:-dist}"

work="$(pwd)/build-openssl"
rm -rf "$work" "$OUT/openssl"
mkdir -p "$work" "$OUT/openssl"
export PATH="$LLVM_BIN:$PATH"

curl -fsSL "https://github.com/openssl/openssl/releases/download/openssl-${OPENSSL_VERSION}/openssl-${OPENSSL_VERSION}.tar.gz" -o "$work/openssl.tar.gz"
tar -C "$work" -xf "$work/openssl.tar.gz"
src="$work/openssl-${OPENSSL_VERSION}"

cd "$src"
./Configure mingw64 \
  no-shared no-pinshared no-asm no-tests no-apps \
  --cross-compile-prefix=x86_64-w64-mingw32- \
  CC="x86_64-w64-mingw32-clang" \
  CFLAGS="-O2 -femulated-tls" \
  --prefix="$OUT/openssl" --openssldir="$OUT/openssl/ssl"
make -j"$(nproc)"
make install_sw

test -f "$OUT/openssl/lib/libcrypto.a" || { echo "libcrypto.a missing"; exit 1; }
tar -C "$OUT" -czf "$OUT/openssl-ucrt.tar.gz" openssl
echo "package: $OUT/openssl-ucrt.tar.gz"
sha256sum "$OUT/openssl-ucrt.tar.gz"

#!/usr/bin/env bash
# Rebuild the llvm-mingw runtime libraries with emulated TLS and no Control Flow Guard, overlaying a
# prebuilt llvm-mingw UCRT toolchain. Haedus's manual-map loader requires the C/C++ runtimes to use
# emulated TLS (the native-runtime TLS gate rejects static TLS) and to carry no CFG load
# configuration. This keeps clang/lld/llvm-ar from the prebuilt release and only recompiles the CRT,
# compiler-rt, libunwind, libc++abi and libc++.
#
# Inputs (environment):
#   LLVM_MINGW_TAG     llvm-mingw release tag (default 20250528 = LLVM 20.1.6)
#   LLVM_MINGW_UBUNTU  prebuilt asset distro (default ubuntu-22.04)
#   OUT                output directory (default dist)
set -euo pipefail

TAG="${LLVM_MINGW_TAG:-20250528}"
UBUNTU="${LLVM_MINGW_UBUNTU:-ubuntu-22.04}"
OUT="${OUT:-dist}"
out_abs="$(cd "$(dirname "$OUT")" && pwd)/$(basename "$OUT")"
mkdir -p "$out_abs"

work="$(pwd)/build-llvm-mingw"
rm -rf "$work"
mkdir -p "$work"
cd "$work"

# Prebuilt toolchain provides clang/lld/llvm-ar and the base headers; it becomes the overlay PREFIX.
curl -fsSL "https://github.com/mstorsjo/llvm-mingw/releases/download/${TAG}/llvm-mingw-${TAG}-ucrt-${UBUNTU}-x86_64.tar.xz" -o tc.tar.xz
mkdir -p toolchain
tar -xf tc.tar.xz -C toolchain --strip-components=1
PREFIX="$work/toolchain"
export PATH="$PREFIX/bin:$PATH"

git clone --depth 1 --branch "$TAG" https://github.com/mstorsjo/llvm-mingw
cd llvm-mingw

# Only the x86_64 runtimes are needed.
export TOOLCHAIN_ARCHS="x86_64"

# The runtime builds normally compile with CFG (-mguard=cf) and native TLS. --disable-cfguard drops
# CFG; inject -femulated-tls so libunwind/libc++abi/libc++ and compiler-rt use emulated TLS.
sed -i 's#CMAKE_C_FLAGS_INIT="$CFGUARD_CFLAGS"#CMAKE_C_FLAGS_INIT="$CFGUARD_CFLAGS -femulated-tls"#' build-libcxx.sh build-compiler-rt.sh
sed -i 's#CMAKE_CXX_FLAGS_INIT="$CFGUARD_CFLAGS"#CMAKE_CXX_FLAGS_INIT="$CFGUARD_CFLAGS -femulated-tls"#' build-libcxx.sh build-compiler-rt.sh
grep -q -- '-femulated-tls' build-libcxx.sh || { echo "failed to inject -femulated-tls into build-libcxx.sh" >&2; exit 1; }

# Rebuild the runtimes into the prefix (replacing the CFG/native-TLS ones from the release).
./build-mingw-w64.sh "$PREFIX" --disable-cfguard
./build-compiler-rt.sh "$PREFIX" --disable-cfguard
./build-libcxx.sh "$PREFIX" --disable-cfguard
./build-mingw-w64-libraries.sh "$PREFIX" --disable-cfguard

tar -C "$work" -cJf "$out_abs/llvm-mingw-emutls.tar.xz" toolchain
echo "package: $out_abs/llvm-mingw-emutls.tar.xz"
sha256sum "$out_abs/llvm-mingw-emutls.tar.xz"

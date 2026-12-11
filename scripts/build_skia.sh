#!/usr/bin/env bash
# Build the static Skia package Haedus consumes, for one target, then emit its manifest and tarball.
#
# Inputs (environment):
#   TARGET        linux-x64 | windows-x64
#   LOCK          path to the Haedus config/render-sdk.json (source of revision + skia_defines)
#   OUT           output directory for the package tree and the tarball (default: dist)
#   LLVM_BIN      directory holding clang/clang++/llvm-ar (linux: Clang 20; windows: llvm-mingw UCRT bin)
#
# The GN configuration mirrors the reference package's recorded gn_args. The renderer's extra
# SK_R32_SHIFT=16 (Linux) is a Haedus compile define, not a Skia build arg, so it is not set here.
#
# For windows-x64 this script applies patch_skia_windows_icu.py, which embeds ICU data inside the
# static archive (manifest patch_profile "windows-icu-data-in-static-archive-v1") so the host needs
# no icudtl.dat, and it builds with compiler-rt emulated TLS. It relies on an llvm-mingw UCRT
# toolchain whose libc++/CRT runtimes satisfy the Haedus no-CFG, emulated-TLS native-runtime gate;
# if the stock llvm-mingw runtimes are rejected, supply a gate-satisfying llvm-mingw via LLVM_BIN.
set -euo pipefail

TARGET="${TARGET:?set TARGET to linux-x64 or windows-x64}"
LOCK="${LOCK:?set LOCK to config/render-sdk.json}"
OUT="${OUT:-dist}"
here="$(cd "$(dirname "$0")" && pwd)"

revision="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["skia"]["revision"])' "$LOCK")"
repo="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["skia"]["repository"])' "$LOCK")"

work="$(pwd)/build-skia"
rm -rf "$work" "$OUT"
mkdir -p "$work" "$OUT"

# Clone Skia at the locked revision and sync its third-party dependencies.
git -C "$work" clone "$repo" skia
git -C "$work/skia" checkout "$revision"
python3 "$work/skia/tools/git-sync-deps"
# Skia fetches its own pinned gn and ninja; depot_tools is not used (its python wrapper shadows
# the system python3 and is not bootstrapped on CI runners).
( cd "$work/skia" && python3 bin/fetch-gn && python3 bin/fetch-ninja )
export PATH="$work/skia/bin:$work/skia/third_party/ninja:$PATH"

cc="${LLVM_BIN}/clang"; cxx="${LLVM_BIN}/clang++"; ar="${LLVM_BIN}/llvm-ar"
case "$TARGET" in
  linux-x64)   target_os=linux; cc_prefix="";                       ;;
  windows-x64) target_os=win;   cc_prefix="x86_64-w64-mingw32-";    ;;
  *) echo "unknown TARGET $TARGET" >&2; exit 2 ;;
esac
cc="${LLVM_BIN}/${cc_prefix}clang"; cxx="${LLVM_BIN}/${cc_prefix}clang++"

extra_target_cflags=""
if [ "$TARGET" = windows-x64 ]; then
  # Build target_os=win with the llvm-mingw (GNU ABI) toolchain instead of MSVC.
  python3 "$here/patch_skia_windows_mingw.py" "$work/skia"
  # Embed ICU data in the static archive (llvm-mingw assembles the data .S) so the host needs no
  # icudtl.dat and the Haedus Windows ICU-data gate passes.
  python3 "$here/patch_skia_windows_icu.py" "$work/skia"
  # The host maps the runtime manually; its TLS gate rejects static TLS, so use emulated TLS.
  extra_target_cflags='"-femulated-tls",'
fi

# skia_defines come from the lock; render-time-only defines are not Skia build args.
mapfile -t defines < <(python3 -c 'import json,sys;[print(d) for d in json.load(open(sys.argv[1]))["skia_defines"]]' "$LOCK")
extra_defines="$(printf '"-D%s",' "${defines[@]}")"

mkdir -p "$work/skia/out/Release"
cat > "$work/skia/out/Release/args.gn" <<EOF
is_official_build=true
is_debug=false
is_component_build=false
is_trivial_abi=false
target_cpu="x64"
target_os="${target_os}"
werror=false
skia_enable_ganesh=true
skia_enable_graphite=false
skia_enable_tools=false
skia_enable_pdf=false
skia_enable_skottie=false
skia_enable_svg=false
skia_enable_skshaper=true
skia_enable_skunicode=true
skia_disable_tracing=true
skia_use_gl=true
skia_gl_standard="gl"
skia_use_egl=false
skia_use_x11=false
skia_use_vulkan=false
skia_use_partition_alloc=false
skia_use_fontconfig=false
skia_use_freetype=true
skia_use_system_freetype2=false
skia_use_freetype_woff2=true
skia_enable_fontmgr_custom_empty=true
skia_enable_fontmgr_custom_directory=false
skia_enable_fontmgr_custom_embedded=false
skia_enable_fontmgr_android=false
skia_enable_fontmgr_win=false
skia_enable_fontmgr_win_gdi=false
skia_enable_android_utils=false
skia_enable_precompile=false
skia_use_dawn=false
skia_use_perfetto=false
skia_use_dng_sdk=false
skia_use_piex=false
skia_use_expat=false
skia_use_xps=false
skia_use_runtime_icu=false
skia_use_icu4x=false
skia_use_client_icu=false
skia_use_libgrapheme=false
skia_use_harfbuzz=true
skia_use_system_harfbuzz=false
skia_use_icu=true
skia_use_system_icu=false
skia_use_wuffs=true
skia_use_libjpeg_turbo_decode=true
skia_use_libjpeg_turbo_encode=true
skia_use_system_libjpeg_turbo=false
skia_use_libpng_decode=true
skia_use_libpng_encode=true
skia_use_system_libpng=false
skia_use_libwebp_decode=true
skia_use_libwebp_encode=true
skia_use_system_libwebp=false
skia_use_system_zlib=false
cc="${cc}"
cxx="${cxx}"
ar="${ar}"
extra_cflags=[${extra_defines}${extra_target_cflags}"-ffile-prefix-map=${work}/skia=."]
EOF
if [ "$TARGET" = windows-x64 ]; then
  printf 'skia_use_mingw=true\n' >> "$work/skia/out/Release/args.gn"
fi

( cd "$work/skia" && ./bin/gn gen out/Release && ninja -C out/Release skia skshaper skunicode_core skunicode_icu )

# Assemble the package tree. Extra files are permitted; the required headers and archives must exist.
pkg="$OUT/skia"
mkdir -p "$pkg/lib" "$pkg/opengl/GL" "$pkg/opengl/KHR" "$pkg/src/core"
# Copy exactly the archives the reference package ships (the four primary libraries plus their real
# static dependencies); do not sweep unused build by-products such as allocator/raw_ptr/dng_sdk/piex.
for a in skia skshaper skunicode_core skunicode_icu \
         brotli freetype2 harfbuzz icu jpeg jpeg12 jpeg16 png skcms webp webp_sse41 wuffs zlib; do
  cp "$work/skia/out/Release/lib$a.a" "$pkg/lib/lib$a.a"
done
cp -r "$work/skia/include" "$pkg/include"
cp -r "$work/skia/modules" "$pkg/modules"
for header in SkChecksum.h SkMathPriv.h SkTHash.h SkTLazy.h SkUTF.h; do
  cp "$work/skia/src/core/$header" "$pkg/src/core/$header"
done
cp "$work/skia/LICENSE" "$pkg/LICENSE"

# Khronos OpenGL headers (the host needs GL/glext.h; the rest match the reference package).
gl=https://raw.githubusercontent.com/KhronosGroup/OpenGL-Registry/main/api/GL
khr=https://raw.githubusercontent.com/KhronosGroup/EGL-Registry/main/api/KHR
for name in glcorearb.h glext.h glxext.h wgl.h wglext.h; do
  curl -fsSL "$gl/$name" -o "$pkg/opengl/GL/$name"
done
curl -fsSL "$khr/khrplatform.h" -o "$pkg/opengl/KHR/khrplatform.h"

compiler_version="$("$cxx" --version)"
compiler=Clang
python3 "$here/make_manifest.py" "$pkg" --lock "$LOCK" --target "$TARGET" \
  --compiler "$compiler" --compiler-version "$compiler_version"

tar -C "$OUT" -czf "$OUT/skia-$TARGET.tar.gz" skia
echo "package: $OUT/skia-$TARGET.tar.gz"
sha256sum "$OUT/skia-$TARGET.tar.gz"

#!/usr/bin/env python3
"""Patch a Skia checkout so target_os="win" can be built with an llvm-mingw (GNU ABI) toolchain.

Stock Skia assumes MSVC for Windows: gn/BUILDCONFIG.gn asserts a VC installation, computes
is_clang=false for win, and selects the msvc toolchain; gn/skia/BUILD.gn and third_party/third_party.gni
emit cl-style flags (/W3, /GR-, /O2, /w, /imsvc, ...) under is_win. This adds a skia_use_mingw arg
that forces is_clang, skips MSVC detection, selects the existing gcc_like toolchain, and routes the
flag/include configs through their GNU branches while keeping the Windows defines Skia needs
(NOMINMAX so <windows.h> does not clobber std::min/max).

Each edit asserts a unique anchor so a Skia revision bump fails loudly.
"""
import pathlib
import sys

EDITS = {
    "gn/BUILDCONFIG.gn": [
        # Declare skia_use_mingw before is_clang is computed.
        ('''declare_args() {
  is_debug = !is_official_build

  # This affects Skia's ABI; must be set consistently for Skia and dependents.
  is_trivial_abi = false
}''',
         '''declare_args() {
  is_debug = !is_official_build

  # This affects Skia's ABI; must be set consistently for Skia and dependents.
  is_trivial_abi = false

  # Build target_os="win" with an llvm-mingw UCRT (GNU ABI) toolchain instead of MSVC.
  skia_use_mingw = false
}'''),
        # mingw's clang is clang even though cc is the full triple path.
        ('''is_clang = is_android || is_ios || is_mac || is_wasm ||
           (cc == "clang" && cxx == "clang++") || clang_win != ""''',
         '''is_clang = skia_use_mingw || is_android || is_ios || is_mac || is_wasm ||
           (cc == "clang" && cxx == "clang++") || clang_win != ""'''),
        # Skip the two MSVC-detection blocks.
        ('''if (target_os == "win") {
  # By default we look for 2017''',
         '''if (target_os == "win" && !skia_use_mingw) {
  # By default we look for 2017'''),
        ('''if (target_os == "win") {
  if (win_toolchain_version == "") {''',
         '''if (target_os == "win" && !skia_use_mingw) {
  if (win_toolchain_version == "") {'''),
        # Select the gcc_like toolchain for mingw.
        ('''if (is_win) {
  # Windows tool chain
  set_default_toolchain("//gn/toolchain:msvc")
  default_toolchain_name = "msvc"
  host_toolchain = "msvc_host"
} else if (is_wasm) {''',
         '''if (is_win && !skia_use_mingw) {
  # Windows tool chain
  set_default_toolchain("//gn/toolchain:msvc")
  default_toolchain_name = "msvc"
  host_toolchain = "msvc_host"
} else if (is_win && skia_use_mingw) {
  # llvm-mingw (GNU ABI) tool chain
  set_default_toolchain("//gn/toolchain:gcc_like")
  default_toolchain_name = "gcc_like"
  host_toolchain = "gcc_like_host"
} else if (is_wasm) {'''),
    ],
    "gn/skia/BUILD.gn": [
        # default config: keep the Windows defines for mingw, route flags through the GNU else branch.
        ('''  if (is_win) {
    if (is_clang && current_cpu == "arm64") {''',
         '''  if (is_win && skia_use_mingw) {
    defines += [ "WIN32_LEAN_AND_MEAN", "NOMINMAX", "_CRT_SECURE_NO_WARNINGS" ]
  }
  if (is_win && !skia_use_mingw) {
    if (is_clang && current_cpu == "arm64") {'''),
        # no_exceptions: also disable exceptions under mingw.
        ('''  # Exceptions are disabled by default on Windows.  (Use /EHsc to enable them.)
  if (!is_win) {''',
         '''  # Exceptions are disabled by default on Windows.  (Use /EHsc to enable them.)
  if (!is_win || skia_use_mingw) {'''),
        # warnings: use the GNU warning set under mingw.
        ('''  if (is_win) {
    cflags += [
      "/W3",  # Turn on lots of warnings.''',
         '''  if (is_win && !skia_use_mingw) {
    cflags += [
      "/W3",  # Turn on lots of warnings.'''),
        # no_rtti: use -fno-rtti under mingw.
        ('''    if (is_win) {
      cflags_cc = [ "/GR-" ]''',
         '''    if (is_win && !skia_use_mingw) {
      cflags_cc = [ "/GR-" ]'''),
        # optimize: use the GNU optimization flags under mingw.
        ('''  if (is_win) {
    cflags = [
      "/O2",''',
         '''  if (is_win && !skia_use_mingw) {
    cflags = [
      "/O2",'''),
    ],
    "third_party/third_party.gni": [
        # third-party include dirs: use -isystem/-I under mingw, not MSVC /imsvc.
        ('''      if (is_win) {
        include_dirs = invoker.include_dirs''',
         '''      if (is_win && !skia_use_mingw) {
        include_dirs = invoker.include_dirs'''),
        # third-party warning suppression: -w under mingw, not cl /w.
        ('''      if (is_win) {
        cflags += [ "/w" ]''',
         '''      if (is_win && !skia_use_mingw) {
        cflags += [ "/w" ]'''),
    ],
    "modules/skcms/BUILD.gn": [
        # skcms SIMD variants: use GNU -mavx2/-mavx512 under mingw, not clang-cl /clang: passthrough.
        ('''  if (is_win) {
    if (is_clang) {
      cflags = [
        "/clang:-mavx2",''',
         '''  if (is_win && !skia_use_mingw) {
    if (is_clang) {
      cflags = [
        "/clang:-mavx2",'''),
        ('''  if (is_win) {
    if (is_clang) {
      cflags = [
        "/clang:-mavx512f",''',
         '''  if (is_win && !skia_use_mingw) {
    if (is_clang) {
      cflags = [
        "/clang:-mavx512f",'''),
    ],
    "BUILD.gn": [
        # SkOpts SIMD variants: use GNU -march under mingw, not MSVC /arch.
        ('''  if (is_win) {
    cflags = [ "/arch:AVX2" ]''',
         '''  if (is_win && !skia_use_mingw) {
    cflags = [ "/arch:AVX2" ]'''),
        ('''  if (is_win) {
    cflags = [ "/arch:AVX512" ]''',
         '''  if (is_win && !skia_use_mingw) {
    cflags = [ "/arch:AVX512" ]'''),
    ],
    "gn/portable/BUILD.gn": [
        # add_exceptions / add_rtti: GNU -fexceptions/-frtti under mingw, not MSVC /EHsc//GR.
        ('''config("add_exceptions") {
  if (is_win) {
    cflags_cc = [ "/EHsc" ]''',
         '''config("add_exceptions") {
  if (is_win && !skia_use_mingw) {
    cflags_cc = [ "/EHsc" ]'''),
        ('''config("add_rtti") {
  if (is_win) {
    cflags_cc = [ "/GR" ]''',
         '''config("add_rtti") {
  if (is_win && !skia_use_mingw) {
    cflags_cc = [ "/GR" ]'''),
    ],
}


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: patch_skia_windows_mingw.py <skia-checkout>", file=sys.stderr)
        return 2
    skia = pathlib.Path(sys.argv[1])
    for relative, edits in EDITS.items():
        path = skia / relative
        text = path.read_text()
        for anchor, replacement in edits:
            if text.count(anchor) != 1:
                raise SystemExit(f"{relative}: expected exactly one of anchor:\n{anchor}\n"
                                 "The Skia revision changed; update patch_skia_windows_mingw.py.")
            text = text.replace(anchor, replacement)
        path.write_text(text)
    print("patched Skia for an llvm-mingw Windows build")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

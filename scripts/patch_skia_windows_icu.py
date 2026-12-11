#!/usr/bin/env python3
"""Patch a Skia checkout so the Windows build embeds ICU data in the static archive.

Stock Skia loads icudtl.dat from disk at runtime on Windows (stubdata.cpp + SkLoadICU.cpp), because
MSVC cannot assemble the GNU-syntax data assembly. llvm-mingw's clang assembler can, so this patch
makes the Windows build take the same embedding path every other target uses:

  * make_data_assembly runs with --win64 (emits `.globl icudt<v>_dat` in `.rdata`, COFF x64).
  * the ICU target links that assembly instead of stubdata.cpp (which would redefine the data
    symbol), SkLoadICU.cpp, and the icudtl.dat copy.
  * SkLoadICU() becomes an inline no-op returning true, so SkUnicode_icu.cpp's call needs no loader.

Each replacement asserts its exact anchor so a Skia revision bump fails loudly instead of silently
producing a package that still depends on icudtl.dat.
"""
import pathlib
import sys

ACTION_ANCHOR = """      if (is_mac || is_ios) {
        args += [ "--mac" ]
      }"""
ACTION_REPLACEMENT = ACTION_ANCHOR + """
      if (is_win) {
        args += [ "--win64" ]
      }"""

DATA_ANCHOR = """    if (is_win) {
      deps = [ ":icudata" ]
      public_defines += [
        "U_NOEXCEPT=",
        "U_STATIC_IMPLEMENTATION",
      ]
      libs = [ "Advapi32.lib" ]
      sources += [
        "../externals/icu/source/stubdata/stubdata.cpp",
        "SkLoadICU.cpp",
      ]
    } else {
      sources += [ "$data_assembly" ]
      deps = [ ":make_data_assembly" ]
    }"""
DATA_REPLACEMENT = """    if (is_win) {
      public_defines += [
        "U_NOEXCEPT=",
        "U_STATIC_IMPLEMENTATION",
      ]
    }
    # Haedus: embed ICU data in the static archive on every target (llvm-mingw assembles the .S),
    # so the host needs no icudtl.dat and loads no ICU data at runtime.
    sources += [ "$data_assembly" ]
    deps = [ ":make_data_assembly" ]"""

LOADICU_ANCHOR = """#if defined(_WIN32) && defined(SK_USING_THIRD_PARTY_ICU)
bool SkLoadICU();
#else
static inline bool SkLoadICU() { return true; }
#endif  // defined(_WIN32) && defined(SK_USING_THIRD_PARTY_ICU)"""
LOADICU_REPLACEMENT = """// Haedus: ICU data is embedded in the static archive, so no runtime load is needed.
static inline bool SkLoadICU() { return true; }"""


def replace(path: pathlib.Path, anchor: str, replacement: str) -> None:
    text = path.read_text()
    count = text.count(anchor)
    if count != 1:
        raise SystemExit(f"{path}: expected exactly one anchor, found {count}. "
                         "The Skia revision changed; update patch_skia_windows_icu.py.")
    path.write_text(text.replace(anchor, replacement))


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: patch_skia_windows_icu.py <skia-checkout>", file=sys.stderr)
        return 2
    skia = pathlib.Path(sys.argv[1])
    build_gn = skia / "third_party/icu/BUILD.gn"
    load_icu = skia / "third_party/icu/SkLoadICU.h"
    replace(build_gn, ACTION_ANCHOR, ACTION_REPLACEMENT)
    replace(build_gn, DATA_ANCHOR, DATA_REPLACEMENT)
    replace(load_icu, LOADICU_ANCHOR, LOADICU_REPLACEMENT)
    print(f"patched {build_gn} and {load_icu} for static Windows ICU data")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

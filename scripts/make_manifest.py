#!/usr/bin/env python3
"""Emit a Haedus Skia package manifest that satisfies native/src/render/CMakeLists.txt.

The package directory must already hold the built archives under lib/, the Skia include/ and
modules/ headers, the five src/core headers the renderer needs, the Khronos opengl/ headers, and
LICENSE. This tool hashes every file and writes manifest.json with the ABI fields locked by
config/render-sdk.json. CMake verifies the manifest against itself and the lock, so the package may
contain extra files; it only requires the four primary archives, at least one dependency archive,
the checked headers, and matching ABI fields.
"""
import argparse
import hashlib
import json
import pathlib
import sys

PRIMARY = ("skia", "skshaper", "skunicode_core", "skunicode_icu")


def sha256(path: pathlib.Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("package", type=pathlib.Path, help="assembled package root")
    parser.add_argument("--lock", type=pathlib.Path, required=True, help="config/render-sdk.json")
    parser.add_argument("--target", required=True, choices=["linux-x64", "windows-x64"])
    parser.add_argument("--compiler", default="Clang", choices=["Clang", "GNU"])
    parser.add_argument("--compiler-version", required=True, help="full `clang --version` output")
    args = parser.parse_args()

    lock = json.loads(args.lock.read_text())
    abi = lock["targets"][args.target]
    root = args.package

    archives = sorted(p.relative_to(root).as_posix() for p in (root / "lib").glob("*.a")
                      if not p.name.endswith(".dll.a"))
    primary = {}
    for name in PRIMARY:
        match = [a for a in archives if a == f"lib/lib{name}.a"]
        if not match:
            print(f"missing primary archive lib/lib{name}.a", file=sys.stderr)
            return 1
        primary[name] = match[0]
    dependencies = [a for a in archives if a not in primary.values()]
    if not dependencies:
        print("no dependency archives found under lib/", file=sys.stderr)
        return 1

    defines = list(lock["skia_defines"])
    if args.target == "linux-x64":
        defines.append("SK_R32_SHIFT=16")

    files = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root).as_posix()
        if relative == "manifest.json":
            continue
        files[relative] = sha256(path)

    for required in ("LICENSE", "include/core/SkCanvas.h", "include/gpu/ganesh/GrDirectContext.h",
                     "include/gpu/ganesh/gl/GrGLAssembleInterface.h",
                     "modules/skshaper/include/SkShaper.h",
                     "modules/skunicode/include/SkUnicode_icu.h", "opengl/GL/glext.h"):
        if required not in files:
            print(f"package is missing required file {required}", file=sys.stderr)
            return 1

    manifest = {
        "schema": lock["schema"],
        "profile": lock["profile"],
        "component": "skia",
        "target": args.target,
        "skia_revision": lock["skia"]["revision"],
        "compiler": args.compiler,
        "runtime": abi["runtime"],
        "tls_model": abi["tls_model"],
        "thread_safe_statics": abi["thread_safe_statics"],
        "tool_versions": {"compiler": args.compiler_version},
        "skia_defines": defines,
        "primary": primary,
        "dependencies": dependencies,
        "files": files,
    }
    if args.target == "windows-x64":
        manifest["icu_data"] = "static"

    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {root / 'manifest.json'} with {len(files)} files, "
          f"{len(dependencies)} dependency archives")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

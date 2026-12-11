# haedus-render-sdk

Dependency repository that builds the external packages the Haedus single-file host links but never
builds itself: the static **Skia** package and the Windows **UCRT static OpenSSL**. Each workflow
publishes a tarball to a GitHub Release; the Haedus `release` workflow then consumes those assets
through its `SKIA_LINUX_URL`, `SKIA_WINDOWS_URL`, and `OPENSSL_UCRT_URL` repository variables.

This keeps package building out of the Haedus repository, as its build policy requires, while still
giving the project a reproducible, automated source of the packages.

## Layout

- `config/render-sdk.json` — a copy of the Haedus lock (Skia revision, ABI targets, `skia_defines`).
  Keep it in sync with `config/render-sdk.json` in the Haedus repository.
- `scripts/build_skia.sh` — checks out Skia at the locked revision, builds the static archives with
  the recorded GN configuration, assembles the package tree (archives, headers, Khronos OpenGL
  headers, LICENSE), and writes the manifest.
- `scripts/make_manifest.py` — emits `manifest.json` in the exact shape
  `native/src/render/CMakeLists.txt` verifies. Validated to reproduce every CMake-checked field of a
  known-good Linux package.
- `scripts/patch_skia_windows_icu.py` — patches the Skia checkout so the Windows build embeds ICU
  data in the static archive (no runtime `icudtl.dat`). Applied automatically by `build_skia.sh`.
- `scripts/build_openssl_ucrt.sh` — builds Windows x64 UCRT static OpenSSL for the host linker.
- `.github/workflows/skia.yml`, `.github/workflows/openssl.yml` — run the builds and publish
  releases.

## Use

1. Run the **skia** workflow (`workflow_dispatch`). It publishes `skia-linux-x64.tar.gz` and
   `skia-windows-x64.tar.gz` to a release tagged `skia-<revision>`.
2. Run the **openssl-ucrt** workflow. It publishes `openssl-ucrt.tar.gz` to `openssl-ucrt-<version>`.
3. In the Haedus repository, set the Actions variables to those release asset URLs:
   - `SKIA_LINUX_URL`   -> `.../releases/download/skia-<rev>/skia-linux-x64.tar.gz`
   - `SKIA_WINDOWS_URL` -> `.../releases/download/skia-<rev>/skia-windows-x64.tar.gz`
   - `OPENSSL_UCRT_URL` -> `.../releases/download/openssl-ucrt-<ver>/openssl-ucrt.tar.gz`
4. Run the Haedus `release` workflow; it downloads these and produces `haedus-lite` and
   `haedus-lite.exe`.

## Status and known work

- **Linux Skia** — the GN configuration and packaging mirror a known-good reference package, and the
  manifest generator is verified against it. The Skia build itself runs only in CI; expect to pin a
  working depot_tools / `git-sync-deps` revision on the first run.
- **Windows Skia** — `build_skia.sh` applies `patch_skia_windows_icu.py` to embed ICU data in the
  static archive (verified to apply cleanly against the locked Skia revision) and builds with
  `-femulated-tls`, so the Haedus Windows ICU-data and TLS gates are addressed in the build. The
  remaining dependency is the toolchain: it needs an llvm-mingw UCRT whose libc++/CRT runtimes
  satisfy the no-CFG, emulated-TLS native-runtime gate. If the stock llvm-mingw runtimes are
  rejected, build a gate-satisfying llvm-mingw in this repository and set `LLVM_MINGW_URL`. The full
  Skia Windows cross build runs only in CI and is not yet end-to-end verified.
- **OpenSSL UCRT** — built with `no-shared no-pinshared no-asm` and `-femulated-tls` so it needs no
  perlasm SEH fix and satisfies the host's manual-map loader. Verify it passes the Haedus Windows
  PE-import and TLS gates on the first cross build.

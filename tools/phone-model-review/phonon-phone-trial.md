# Phonon phone speed trial, 2026-11-29

The live Mopvox Phonon path already uses ARM64 NEON dot-product `int8w`, four
threads, and no expanded encoder-code cache. `native/phonon2_jni.c` reads synced
weights into memory before `p2_engine_open_mem`, avoiding the shared-storage mmap
cold stall. Keyboard-show and engine-selection preloading are already in place.

Upstream C engine HEAD remains `c4b860f6ad745369d6f21599d6e23d381c1fcc7a`
(verified with GitHub commits API on November 29). The installed Phonon 2.5 English
source revision remains current `da200358d638886bc96c758c672ad5568828b119`.
There is no newer C implementation to pick up. The transcrust Rust engine has
AVX2/FMA exact FP32 and a scalar non-x86 fallback; an ARM port of its present
kernel would not retain the phone C engine's packed int8 dot-product route.

## Trial artifact

`mopvox-phone-model-trial.patch` applies to the four Mopvox source/manifest files it touches
and leaves default `Phonon.load(dir)` behavior at four threads/cache off.
It adds trial-only choices to Setup → Phonon comparison:

- Phonon 2.5 · 4 threads (current)
- Phonon 2.5 · 2 threads
- Phonon 2.5 · 3 threads
- Phonon 2.5 · 4 threads + cache

The same native process-global pool and arithmetic mode are initialized only
once. Each condition therefore uses the existing isolated measurement process;
Close trial terminates that process before another run. JSON schema 4 and its
filename carry the condition; load/decode times, sampled RSS/PSS, kernel peak RSS,
CPU time and thermal status remain measured. Thermal status is now also visible
in the readable summary (0 none, 1 light, 2 moderate, 3 severe).

The upstream cache expands encoder codes by about 604 MB. Its claimed ~30%
short-utterance speed improvement is an Apple result, not a measured Pixel win.
The cache does not change the `int8w` arithmetic. Compare text as well as speed,
load time and RAM. A lower thread count may reduce synchronization or heat;
that is a hypothesis, not a demonstrated improvement.

## Phone loop

Install `~/syncthing/mopvox/mopvox-phone-model-trial-2026-11-29.apk`, then open
Mopvox → Phonon comparison. Pick the same WAV for every condition. Start with
current 4 threads, close the finished trial, let the phone cool, and try 2/3
threads and 4+cache. Repeat the current baseline last. Reports return under
`~/syncthing/mopvox/phonon-trial/results/`. The live keyboard's default Phonon
configuration is unchanged.

The earlier November 23 runs were already throttled: 69.08 seconds of audio
needed 12.806/13.006 seconds of decode at thermal status 2; a 49.72-second take
needed 8.891/9.353 seconds at thermal 2→3. Their peak process RSS was
596376/585116 KiB. Those recordings/reports remain outside Git; no household
transcript is copied here. Do not interpret differences between those dates
and fresh runs as a kernel speed win.

## Rebuild staging

The trial source/build lives at `/tmp/mopvox-phonon-trial`. Only its four-file
patch is intended for application to Mopvox. Its temporary `app/build.gradle.kts`
points FetchContent at the already pinned source cache, and its temporary
`flake.nix` omits an unused Rust download because it reuses the existing unchanged
Rust FFI libraries. Neither workaround is part of the patch. The four verified source/manifest changes were also persisted in Mopvox after checking
that those files had no pre-existing changes. Other pending Mopvox edits, its
defaults, build configuration and lockfile were preserved.

```sh
cd /tmp/mopvox-phonon-trial && nix develop path:. --override-input config path:/home/john/repos/config --no-write-lock-file -c ./gradlew :app:assembleDebug -PdecisionJniDir=/home/john/repos/mopvox/app/build/decision-jni --console=plain
```

Sources: [C implementation and cache option](https://github.com/eschmidbauer/phonon-2-c),
[Phonon 2.5 English weights](https://huggingface.co/FermionResearch/Phonon-2.5-English).

Build verification: core/app Kotlin and ARM64 C JNI executed; 41 tasks executed,
BUILD SUCCESSFUL in 48s. APK 94,058,023 bytes, SHA256
`55c65b505a371a27c09648c80c61d55c24d41d5eaf9db2b2d2f397c539ceacea`.
Build log: `/tmp/mopvox-phonon-trial-gradle.log`.

## Combined Nemotron trial

The final APK also adds **Nemotron Aug · original graph** and **Nemotron Aug ·
compact graph** to this same screen. The compact sibling directory is
`models/nemotron-speech-en-0.6b-ebe59e5a-1120ms-int4-compact`. Buttons stay disabled
until the required files arrive. Each uses its own fresh process and four threads.
Unlike the Phonon comparison pieces, Nemotron receives the entire WAV in 480-sample
chunks with streaming encoder and decoder caches kept continuously across it.
The summary reports the native Kotlin frontend, encoder, and joint timing as well
as total decode, load, RAM and thermal state. Compare original/compact text on the
same WAV, including the last word; both passes reset stream state while retaining
the loaded model.

Final delivery: `~/syncthing/mopvox/mopvox-phone-model-trial-2026-11-29.apk`,
94,361,254 bytes, SHA256
`a43e2369e78466c2564f2597cfe9f989d48854e323b1b6dbb2ed09f41f55a7ea`.
Final build log `/tmp/mopvox-phone-model-trial-gradle.log`: app Kotlin executed,
BUILD SUCCESSFUL in 9s (10 tasks executed, 31 up-to-date). The earlier Phonon-only
APK/patch is superseded by this combined delivery. The combined patch matches the
persisted four-file Mopvox diff; pending EngineHost/Nemotron/Handover edits were
preserved.

## Packed-runtime reuse edge

Redux and Phonon share FastConformer geometry, but the packed scale contract is
different. Redux `ternary.json` applies a scale per output row **and 128-input
group**. The pinned C engine's `FiveValueB` carries one lo/hi pair per whole
output row. A lossless Redux-container translation into that current C format
therefore needs group-scale accumulation support; matching layer dimensions and
ternary being a subset of five-value weights do not by themselves preserve the
weights. The ONNX 2-bit route keeps the source's 128-element groups.

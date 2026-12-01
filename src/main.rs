mod audio;
mod asr_memory;
mod config;
mod control;
mod corpus;
use transcrust_core::correction;
mod decision;
mod granite;
#[allow(dead_code)]
mod harper_reference;
mod hotkey;
mod inject;
mod mode;
mod model;
mod moonshine;
mod nemotron;
mod normalise;
mod observe;
mod parakeet;
use transcrust_core::parakeet_ort;
mod phonon;
mod picker;
use transcrust_core::postprocess;
mod review;
mod state;
mod transcription;
mod tray;
mod trayicon;
mod wav;

use std::sync::{Arc, OnceLock};
use tokio::runtime::Runtime;

#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

static RUNTIME: OnceLock<Runtime> = OnceLock::new();

pub fn runtime() -> &'static Runtime {
    RUNTIME.get_or_init(|| {
        tokio::runtime::Builder::new_multi_thread()
            .worker_threads(2)
            .enable_all()
            .build()
            .expect("Failed to create Tokio runtime")
    })
}

pub fn spawn<F>(f: F) -> tokio::task::JoinHandle<F::Output>
where
    F: std::future::Future + Send + 'static,
    F::Output: Send + 'static,
{
    runtime().spawn(f)
}

#[derive(Clone, Copy)]
struct RunMode {
    smoke: bool,
    dec: bool,
    backend: decision::Backend,
    /// Toggle-driven dictation for long-form: `--toggle` starts and stops
    /// instead of a key being held down. Off by default; the hold-to-talk path
    /// is untouched by this flag.
    long: bool,
}

fn main() {
    let (args, backend, selected) = decision::Backend::arguments(std::env::args().collect())
        .unwrap_or_else(|e| {
            eprintln!("{e}");
            std::process::exit(2)
        });
    let run_mode = RunMode {
        smoke: args.iter().any(|arg| arg == "--smoke"),
        dec: selected || args.iter().any(|arg| arg == "--dec"),
        backend,
        long: args.iter().any(|arg| arg == "--long"),
    };

    match args.get(1).map(|s| s.as_str()) {
        Some("--smoke") => {}
        Some("--dec") => {}
        // Falls through to the daemon startup below, the same way --smoke does.
        Some("--long") => {}
        Some("--correct-chord") => {}
        Some("--toggle") => {
            match control::request_toggle() {
                Ok(()) => println!("transcrust toggle signal sent"),
                Err(e) => {
                    eprintln!("Toggle failed: {e}");
                    std::process::exit(1);
                }
            }
            return;
        }
        Some("--review-window") => {
            if let Err(error) = review::run_window() {
                eprintln!("{error}");
                std::process::exit(1);
            }
            return;
        }
        Some("--correct") => {
            match control::request_correct() {
                Ok(()) => println!("transcrust correction requested"),
                Err(e) => {
                    eprintln!("Correction failed: {e}");
                    std::process::exit(1);
                }
            }
            return;
        }
        Some("--pick") => {
            match control::request_pick() {
                Ok(()) => println!("transcrust pick signal sent"),
                Err(e) => {
                    eprintln!("Pick failed: {e}");
                    std::process::exit(1);
                }
            }
            return;
        }
        Some("--quit") => {
            match control::request_quit() {
                Ok(()) => println!("transcrust quit signal sent"),
                Err(e) => {
                    eprintln!("Quit failed: {e}");
                    std::process::exit(1);
                }
            }
            return;
        }
        Some("--probe-onnx") => {
            let Some(path) = args.get(2) else {
                eprintln!("Usage: transcrust --probe-onnx /path/to/model.onnx");
                std::process::exit(1);
            };
            run_probe_suite(std::slice::from_ref(&std::path::PathBuf::from(path)));
            return;
        }
        Some("--probe-suite") => {
            let paths: Vec<std::path::PathBuf> =
                args.iter().skip(2).map(std::path::PathBuf::from).collect();
            if paths.is_empty() {
                eprintln!("Usage: transcrust --probe-suite /path/to/model1.onnx [/path/to/model2.onnx ...]");
                std::process::exit(1);
            }
            run_probe_suite(&paths);
            return;
        }
        Some("--granite-smoke") => {
            let Some(path) = args.get(2) else {
                eprintln!("Usage: transcrust --granite-smoke /path/to/granite-model-dir");
                std::process::exit(1);
            };
            init_ort_default();
            match model::granite_onnx_path(std::path::Path::new(path)) {
                Some(graph) => println!("Granite model: {}", graph.display()),
                None => {
                    eprintln!("No Granite ONNX graph in {path}");
                    std::process::exit(1);
                }
            }
            match granite::run_model_smoke(std::path::Path::new(path)) {
                Ok(text) => {
                    // Run the shared post-transcription pipeline here too, so this
                    // path shows the same text the live hotkey path would inject.
                    println!("Granite smoke passed; synthetic-audio transcript: {text:?}");
                    println!(
                        "  post-processed: {:?}",
                        postprocess::fix_transcription(&text)
                    );
                }
                Err(error) => {
                    eprintln!("Granite smoke failed: {error}");
                    std::process::exit(1);
                }
            }
            return;
        }
        Some("--record") => {
            // Capture through the same cpal device the hotkey path uses, so a
            // clip banked here is byte-comparable with one banked live.
            let _ = runtime();
            runtime().block_on(run_record());
            return;
        }
        Some("--asr-memory") => {
            if args.len() < 5 {
                eprintln!("Usage: transcrust --asr-memory MODEL_DIR WAV OUTPUT_DIR [cycles=3]");
                std::process::exit(1);
            }
            let cycles = args
                .get(5)
                .map(|s| s.parse::<usize>())
                .transpose()
                .unwrap_or_else(|_| {
                    eprintln!("invalid cycle count");
                    std::process::exit(1)
                })
                .unwrap_or(3);
            init_ort_default();
            if let Err(error) = runtime().block_on(asr_memory::run(
                std::path::Path::new(&args[2]),
                std::path::Path::new(&args[3]),
                std::path::Path::new(&args[4]),
                cycles,
            )) {
                eprintln!("ASR memory probe failed: {error}");
                std::process::exit(1);
            }
            return;
        }
        Some("--bench") => {
            let paths: Vec<std::path::PathBuf> =
                args.iter().skip(2).map(std::path::PathBuf::from).collect();
            if paths.is_empty() {
                eprintln!("Usage: transcrust --bench audio.wav [audio2.wav ...]");
                std::process::exit(1);
            }
            init_ort_default();
            let _ = runtime();
            runtime().block_on(run_bench(&paths));
            return;
        }
        Some("--wav") => {
            // Offline twin of the hotkey path: same engine seam, same
            // post-processing, no injection. Writes `<name>.md` beside each WAV.
            let mut paths: Vec<std::path::PathBuf> = Vec::new();
            let mut mode_filter: Option<String> = None;
            let mut output_dir: Option<std::path::PathBuf> = None;
            let mut paced = false;
            let mut rest = args.iter().skip(2);
            while let Some(arg) = rest.next() {
                if arg == "--mode" {
                    let Some(value) = rest.next() else {
                        eprintln!("--mode needs a value, e.g. --mode granite");
                        std::process::exit(1);
                    };
                    mode_filter = Some(value.clone());
                } else if arg == "--output-dir" {
                    output_dir = Some(std::path::PathBuf::from(
                        rest.next().expect("--output-dir needs a directory"),
                    ));
                } else if arg == "--paced" {
                    paced = true;
                } else if arg == "--dec" {
                    // RunMode owns the backend flag; it is not a WAV path.
                } else {
                    paths.push(std::path::PathBuf::from(arg));
                }
            }
            if paths.is_empty() {
                eprintln!(
                    "Usage: transcrust --wav audio.wav [audio2.wav ...] [--mode <substring>]"
                );
                std::process::exit(1);
            }
            init_ort_default();
            let _ = runtime();
            let config = config::load();
            runtime().block_on(wav::run(
                &paths,
                mode_filter.as_deref(),
                &config,
                run_mode.dec.then_some(run_mode.backend),
                output_dir.as_deref(),
                paced,
            ));
            return;
        }
        Some("--normalise") => {
            // Text in, text out. Reads stdin so it composes with `--wav` output
            // and with anything else that produces a transcript.
            let models = dirs::data_dir()
                .unwrap_or_default()
                .join("transcrust/models");
            let gguf_dir = models.join("s1-mini-gguf");
            let onnx_dir = args
                .get(2)
                .map(std::path::PathBuf::from)
                .unwrap_or_else(|| models.join("s1-mini-onnx"));
            let style = normalise::Style {
                structure: if args.iter().any(|a| a == "--lists") {
                    "lists"
                } else {
                    "prose"
                },
                ..normalise::Style::default()
            };
            init_ort_default();
            let started = std::time::Instant::now();
            let mut model = match normalise::Normaliser::load(&gguf_dir, &onnx_dir) {
                Ok(model) => model,
                Err(error) => {
                    eprintln!("{error}");
                    std::process::exit(1);
                }
            };
            eprintln!(
                "{} ready in {:.2}s",
                model.backend(),
                started.elapsed().as_secs_f64()
            );

            let mut input = String::new();
            if let Err(error) = std::io::Read::read_to_string(&mut std::io::stdin(), &mut input) {
                eprintln!("failed to read stdin: {error}");
                std::process::exit(1);
            }
            let started = std::time::Instant::now();
            match model.normalise(input.trim(), style) {
                Ok(text) => {
                    let elapsed = started.elapsed().as_secs_f64();
                    let words = text.split_whitespace().count();
                    eprintln!("{words} words in {elapsed:.2}s");
                    println!("{text}");
                }
                Err(error) => {
                    eprintln!("{error}");
                    std::process::exit(1);
                }
            }
            return;
        }
        Some("--moonshine") => {
            // Evaluation surface, not yet an engine: the question is cold load
            // time against Parakeet and Granite on the same clips.
            let Some(dir) = args.get(2) else {
                eprintln!("Usage: transcrust --moonshine /path/to/moonshine-dir <audio.wav>");
                std::process::exit(1);
            };
            let Some(wav) = args.get(3) else {
                eprintln!("Usage: transcrust --moonshine /path/to/moonshine-dir <audio.wav>");
                std::process::exit(1);
            };
            init_ort_default();
            let started = std::time::Instant::now();
            let mut model = match moonshine::LoadedMoonshine::load(std::path::Path::new(dir)) {
                Ok(model) => model,
                Err(error) => {
                    eprintln!("{error}");
                    std::process::exit(1);
                }
            };
            println!("cold load: {:.2}s", started.elapsed().as_secs_f64());
            let (samples, rate) = match audio::read_wav_mono(std::path::Path::new(wav)) {
                Ok(pair) => pair,
                Err(error) => {
                    eprintln!("{error}");
                    std::process::exit(1);
                }
            };
            let seconds = samples.len() as f64 / rate as f64;
            let audio_16k = audio::resample_to_16k(&samples, rate);
            let started = std::time::Instant::now();
            match model.transcribe(&audio_16k) {
                Ok(text) => {
                    let elapsed = started.elapsed().as_secs_f64();
                    println!(
                        "audio {seconds:.2}s  wall {elapsed:.2}s  RTF {:.3}",
                        elapsed / seconds
                    );
                    println!("text: {text:?}");
                    println!(
                        "post-processed: {:?}",
                        postprocess::fix_transcription(&text)
                    );
                }
                Err(error) => {
                    eprintln!("{error}");
                    std::process::exit(1);
                }
            }
            return;
        }
        Some("--parakeet-direct") => {
            let _ = config::load();
            // Drives encoder + joint through `ort` instead of `parakeet-rs`,
            // and prints the per-token evidence the crate discards.
            let Some(path) = args.get(2) else {
                eprintln!(
                    "Usage: transcrust --parakeet-direct /path/to/parakeet-model-dir [audio.wav]"
                );
                std::process::exit(1);
            };
            let wav = args.get(3).map(std::path::Path::new);
            init_ort_default();
            let dir = std::path::Path::new(path);
            match model::parakeet_direct_graphs(dir) {
                Some(graphs) => {
                    println!("preprocessor: {}", graphs.preprocessor.display());
                    println!("encoder:      {}", graphs.encoder.display());
                    println!("joint:        {}", graphs.decoder_joint.display());
                }
                None => {
                    eprintln!("No direct-drive graph set in {path}.");
                    eprintln!("It needs nemo128.onnx alongside the encoder and decoder_joint:");
                    eprintln!("  curl -L -o {path}/nemo128.onnx \\");
                    eprintln!("    https://huggingface.co/istupakov/parakeet-tdt-0.6b-v3-onnx/resolve/main/nemo128.onnx");
                    std::process::exit(1);
                }
            }
            match parakeet_ort::run_model_smoke(dir, wav) {
                Ok(decoded) => {
                    let mut model = match parakeet_ort::LoadedParakeet::load(dir) {
                        Ok(model) => model,
                        Err(error) => {
                            eprintln!("{error}");
                            std::process::exit(1);
                        }
                    };
                    println!("text: {:?}", decoded.text);
                    println!(
                        "post-processed: {:?}",
                        postprocess::fix_transcription(&decoded.text)
                    );
                    println!("{} tokens", decoded.tokens.len());
                    if let Some(first) = decoded.tokens.first() {
                        let last = decoded.tokens.last().unwrap_or(first);
                        println!(
                            "  speech spans {:.2}s–{:.2}s",
                            parakeet_ort::frame_to_seconds(first.frame),
                            parakeet_ort::frame_to_seconds(last.frame)
                        );
                    }
                    println!("  word confidences (min over sub-tokens):");
                    for (word, confidence) in decoded.word_confidences(model.vocabulary()) {
                        println!("    {confidence:>6.3}  {word}");
                    }
                    let _ = &mut model;
                }
                Err(error) => {
                    eprintln!("Parakeet direct drive failed: {error}");
                    std::process::exit(1);
                }
            }
            return;
        }
        Some("--download-model") => {
            let model_name = args.get(2).map(|s| s.as_str());
            let _ = runtime();
            runtime().block_on(async {
                match model::download_model(model_name).await {
                    Ok(path) => println!("Done: {}", path.display()),
                    Err(e) => {
                        eprintln!("Download failed: {e}");
                        std::process::exit(1);
                    }
                }
            });
            return;
        }
        Some("--doctor") => {
            run_doctor();
            return;
        }
        Some("--fix") | Some("--fix-long") => {
            let _ = config::load();
            let input = args[2..]
                .iter()
                .filter(|a| a.as_str() != "--dec")
                .cloned()
                .collect::<Vec<_>>()
                .join(" ");
            if input.is_empty() {
                eprintln!("Usage: transcrust --fix <text> [--dec]");
                std::process::exit(1);
            }
            let long = args[1] == "--fix-long";
            if run_mode.dec {
                runtime().block_on(async {
                    let observer =
                        observe::Observer::dec_probe().expect("initialize decision probe log");
                    let dec = decision::Decision::start(&observer, run_mode.backend).await;
                    let shaped = if long {
                        mode::apply_profile(mode::Profile::Long, &input)
                    } else {
                        input.clone()
                    };
                    let cleaned = postprocess::fix_transcription(&shaped);
                    let started = std::time::Instant::now();
                    let mut outcome = dec.adjudicate(&cleaned, &observer).await;
                    outcome.audit["source"] = serde_json::json!("--fix");
                    decision::log_delivery(
                        &observer,
                        &input,
                        &outcome.text,
                        0.0,
                        started.elapsed().as_secs_f32(),
                        outcome.audit,
                    );
                    println!("{}", outcome.text);
                });
            } else if long {
                let shaped = mode::apply_profile(mode::Profile::Long, &input);
                println!("profile:  {shaped}");
                println!("injected: {}", postprocess::fix_transcription(&shaped));
            } else {
                println!("{}", postprocess::fix_transcription(&input));
            }
            return;
        }
        Some("--keys") => {
            // Choosing a push-to-talk chord was guesswork: nothing reported what
            // the daemon actually receives, or that a chord only fires when every
            // modifier is already down when the trigger lands.
            let config = config::load();
            let _ = runtime();
            runtime().block_on(hotkey::probe_keys(config.hotkey.device.as_deref()));
            return;
        }
        Some("--list-devices") => {
            hotkey::list_devices();
            println!();
            audio::AudioCapture::list_devices();
            return;
        }
        Some("--config") => {
            println!("{}", config::config_path().display());
            return;
        }
        Some("--version") => {
            println!("transcrust {}", env!("CARGO_PKG_VERSION"));
            return;
        }
        Some("--help" | "-h") => {
            println!("transcrust — Observable push-to-talk voice input");
            println!();
            println!("Usage: transcrust [OPTION]");
            println!();
            println!("Options:");
            println!(
                "  --probe-onnx <PATH>         Probe a single ONNX file across builder variants"
            );
            println!(
                "  --probe-suite <PATH...>     Probe multiple ONNX files across builder variants"
            );
            println!(
                "  --granite-smoke <DIR>       Run Granite frontend, ONNX, CTC, and tokenizer"
            );
            println!("  --parakeet-direct <DIR> [WAV]  Drive Parakeet's graphs directly; print confidences");
            println!(
                "  --smoke                     Log phases and bank dictation WAV/JSON for replay"
            );
            println!(
                "  --long                      Run the daemon in toggle mode for long dictation"
            );
            println!(
                "  --toggle                    Tell a --long daemon to start or stop recording"
            );
            println!("  --correct-chord <C-A-c>      Optional daemon correction chord (also configurable)");
            println!("  --dec                       Contextual vocabulary decisions with rules and UltraBERT INT4");
            println!("  --dec-backend ultra|d1      Choose decision backend; default ultra; enables --dec");
            println!("  --correct                   Edit and replace the last dictation on a running daemon");
            println!(
                "  --pick                      Open the fuzzel mode picker on a running daemon"
            );
            println!("  --quit                      Ask a running transcrust instance to exit");
            println!("  --doctor                    Print phase-relevant environment info");
            println!("  --fix <TEXT>                Run the post-processing pipeline on TEXT and print it");
            println!(
                "  --fix-long <TEXT>           Same, but through the \"— Long\" mode profile first"
            );
            println!("  --wav <WAV...> [--mode M]   Transcribe files offline; write <name>.md beside each");
            println!("  --asr-memory DIR WAV OUT   Measure ASR load, inference and unload against 350 MB");
            println!("  --normalise [DIR] [--lists]  Clean a transcript on stdin with s1-mini");
            println!(
                "  --bench <WAV...>            Time every installed engine on the same recordings"
            );
            println!(
                "  --record                    Record a clip to the corpus dir; Enter to stop"
            );
            println!("  --download-model [MODEL]    Download a Parakeet model");
            println!();
            println!("Available models for --download-model:");
            println!("  parakeet-tdt-0.6b-int4      INT4 quantised, ~409 MB (default)");
            println!("  parakeet-tdt-0.6b           FP32 full precision, ~1.4 GB");
            println!();
            println!("Models are saved to ~/.local/share/transcrust/models/");
            println!("  --keys                      Watch keyboard events; name the chord to bind");
            println!("  --list-devices              List keyboard and audio devices");
            println!("  --config                    Print config path");
            println!("  --version                   Print version");
            println!("  --help                      Show this help");
            return;
        }
        Some(flag) => {
            eprintln!("Unknown flag: {flag}");
            eprintln!("Run with --help for usage");
            std::process::exit(1);
        }
        None => {}
    }

    init_ort_default();
    let _ = runtime();
    let mut config = config::load();
    if let Some(index) = args.iter().position(|a| a == "--correct-chord") {
        let Some(chord) = args
            .get(index + 1)
            .filter(|c| hotkey::parse_chord(c).is_some())
        else {
            eprintln!("--correct-chord needs a valid chord, e.g. C-A-c");
            std::process::exit(1);
        };
        config.hotkey.correct_chord = Some(chord.clone());
    }
    runtime().block_on(run(config, run_mode));
}

fn run_probe_suite(paths: &[std::path::PathBuf]) {
    let observer =
        observe::Observer::new(120, false, true).expect("Failed to initialize probe observer");
    init_ort_for_probe(&observer);
    observer.phase(
        "startup",
        &format!("log file: {}", observer.log_path().display()),
    );
    for path in paths {
        observer.phase("startup", &format!("probe path: {}", path.display()));
    }

    // Interface first, probes second.
    //
    // `run_probe_suite` fails if *any* builder variant fails, and a model with
    // external weights (`*.onnx_data`) can never pass the in-memory variants —
    // ORT resolves the sidecar relative to a file path it does not have. Exiting
    // on that denied the interface listing to precisely the models whose
    // interface is least guessable.
    for path in paths {
        println!("\n{}", path.display());
        match ort::session::Session::builder().and_then(|mut b| b.commit_from_file(path)) {
            Ok(session) => {
                for input in session.inputs() {
                    println!("  in   {input:?}");
                }
                for output in session.outputs() {
                    println!("  out  {output:?}");
                }
            }
            Err(error) => println!("  could not open for interface listing: {error}"),
        }
    }

    if let Err(e) = parakeet::run_probe_suite(&observer, paths, std::time::Duration::from_secs(20))
    {
        observer.error("probe", &e);
        std::process::exit(1);
    }
}

fn init_ort_default() {
    let _ = ort::init()
        .with_name("transcrust")
        .with_telemetry(false)
        .commit();
}

fn init_ort_for_probe(observer: &observe::Observer) {
    let _ = observer;
    let _ = ort::init()
        .with_name("transcrust")
        .with_telemetry(false)
        .commit();
}

async fn run(mut config: config::Config, run_mode: RunMode) {
    // Human smoke failures need the exact microphone input for replay.
    config.observe.corpus |= run_mode.smoke;
    let observer = observe::Observer::new(
        config.observe.sample_chars,
        config.observe.desktop_notifications,
        run_mode.smoke,
    )
    .expect("Failed to initialize observer");
    observer.phase(
        "startup",
        &format!("log file: {}", observer.log_path().display()),
    );
    if run_mode.smoke {
        observer.phase("startup", "smoke mode enabled");
    }
    observer.phase(
        "startup.corpus",
        &if config.observe.corpus {
            format!("audio banking enabled: {}", corpus::dir().display())
        } else {
            "audio banking disabled".to_string()
        },
    );
    let _pid_guard = match control::write_pid_file() {
        Ok(guard) => Some(guard),
        Err(e) => {
            observer.error("startup", &e);
            None
        }
    };

    let decision = if run_mode.dec {
        Some(Arc::new(
            decision::Decision::start(&observer, run_mode.backend).await,
        ))
    } else {
        None
    };

    // Modes, not models: `Granite — Long` is the same directory with a
    // different profile, so the switchable unit carries both.
    let installed = mode::discover_modes(config.model.path.as_deref());
    if installed.is_empty() {
        observer.error("startup", "No supported ASR model found");
        for path in model::explain_search_paths() {
            observer.phase("startup", &format!("searched: {path}"));
        }
        return;
    }
    for found in &installed {
        observer.phase(
            "startup",
            &format!("found {}: {}", found.label, found.model.path.display()),
        );
    }

    // Head of the list is the default; the tray can move to any other entry.
    let mut active_engine = 0usize;
    let model_path = installed[active_engine].model.path.clone();
    observer.phase("startup", &format!("model: {}", model_path.display()));
    for result in model::probe_model_files(&model_path) {
        observer.phase("startup.probe", &result);
    }

    let audio = match audio::AudioCapture::new(config.audio.device.as_deref()) {
        Ok(audio) => Arc::new(audio),
        Err(e) => {
            observer.error("audio", &e);
            return;
        }
    };

    let state = Arc::new(state::StateMachine::new());
    let mut correction_state_rx = state.rx.clone();
    let mut correction_pending = false;
    let (engine_request_tx, mut engine_request_rx) = tokio::sync::mpsc::unbounded_channel();
    // The picker is a second front end onto this same channel, so it gets a
    // clone rather than a mechanism of its own.
    let picker_request_tx = engine_request_tx.clone();
    let (correct_tx, mut correct_rx) = tokio::sync::mpsc::unbounded_channel::<()>();
    let last_dictation = Arc::new(std::sync::Mutex::new(review::load_last()));
    let (active_engine_tx, active_engine_rx) = tokio::sync::watch::channel(active_engine);
    spawn(tray::run_tray(
        state.rx.clone(),
        observer.log_path().display().to_string(),
        installed.iter().map(|model| model.label.clone()).collect(),
        active_engine_rx,
        engine_request_tx,
        correct_tx.clone(),
    ));
    if let Some(chord) = &config.hotkey.correct_chord {
        observer.phase("startup", &format!("correct last dictation: {chord}"));
    }
    let (hotkey_tx_for_toggle, mut hotkey_rx) = hotkey::listen(&config.hotkey).await;
    let mut transcription = match build_service(&installed[active_engine].model, &config) {
        Ok(service) => service,
        Err(e) => {
            observer.error("startup", &e);
            return;
        }
    };
    let mut active_audio_rx: Option<std::sync::mpsc::Receiver<Vec<f32>>> = None;
    let mut active_capture = None;

    // Only a --long daemon listens for SIGUSR1. Registered before the loop so a
    // toggle that arrives during model load is queued rather than killing the
    // process — the default disposition for SIGUSR1 is terminate.
    // **Always** register, even outside long mode.
    //
    // The default disposition for SIGUSR1 is *terminate*, so a daemon that does
    // not handle it dies silently the first time someone runs
    // `transcrust --toggle` against it — measured, not theorised. Catching it
    // unconditionally turns a lost dictation session into a log line.
    let mut toggle_signal =
        match tokio::signal::unix::signal(tokio::signal::unix::SignalKind::user_defined1()) {
            Ok(stream) => {
                if run_mode.long {
                    observer.phase(
                        "startup",
                        "long mode: recording starts and stops on `transcrust --toggle`",
                    );
                }
                Some(stream)
            }
            Err(error) => {
                observer.error("startup", &format!("failed to listen for SIGUSR1: {error}"));
                None
            }
        };

    // Correction uses SIGURG, whose default is ignore (safe against old daemons).
    let mut correct_signal =
        tokio::signal::unix::signal(tokio::signal::unix::SignalKind::from_raw(libc::SIGURG))
            .expect("register SIGURG correction handler");
    // SIGUSR2 carries `transcrust --pick`. Registered unconditionally and in
    // every run mode for exactly the reason SIGUSR1 is: the default disposition
    // is *terminate*, so a daemon that does not handle it dies silently the
    // first time the compositor binding fires.
    let mut pick_signal =
        match tokio::signal::unix::signal(tokio::signal::unix::SignalKind::user_defined2()) {
            Ok(stream) => Some(stream),
            Err(error) => {
                observer.error("startup", &format!("failed to listen for SIGUSR2: {error}"));
                None
            }
        };
    if !picker::is_available() {
        observer.phase(
            "startup",
            "fuzzel not on PATH; `transcrust --pick` will log and continue",
        );
    }

    loop {
        tokio::select! {
            Some(()) = async {
                match toggle_signal.as_mut() {
                    Some(stream) => stream.recv().await,
                    // No SIGUSR1 stream outside --long mode: park forever so
                    // this arm never fires and never busy-loops.
                    None => std::future::pending().await,
                }
            } => {
                // Capture is a property of the mode now. `--long` still forces
                // Toggle on everything, because route 2 is toggled Parakeet.
                let capture = if run_mode.long {
                    mode::Capture::Toggle
                } else {
                    installed[active_engine].capture
                };
                if capture != mode::Capture::Toggle {
                    observer.phase(
                        "toggle",
                        &format!(
                            "ignored: {} is hold-to-talk; start the daemon with --long to toggle it",
                            installed[active_engine].label
                        ),
                    );
                    observer.notify("Transcrust", "This mode is hold-to-talk; toggle ignored");
                    continue;
                }
                // The state machine already guards both transitions, so a
                // toggle is a translation rather than a new path.
                let event = match state.current() {
                    state::AppState::Idle => hotkey::HotkeyEvent::Pressed,
                    state::AppState::Recording => hotkey::HotkeyEvent::Released,
                    other => {
                        observer.phase(
                            "toggle",
                            &format!("ignored: busy ({other:?})"),
                        );
                        continue;
                    }
                };
                if hotkey_tx_for_toggle.send(event).await.is_err() {
                    observer.error("toggle", "hotkey channel closed");
                }
            }
            Some(()) = correct_signal.recv() => {
                let _ = correct_tx.send(());
            }
            changed = correction_state_rx.changed() => {
                if changed.is_ok() && correction_pending && *correction_state_rx.borrow() == state::AppState::Idle {
                    correction_pending = false;
                    let _ = correct_tx.send(());
                }
            }
            Some(()) = correct_rx.recv() => {
                // Text is already visible during Complete's short icon dwell.
                // Queue the gesture instead of losing a fast correction request.
                if state.current() == state::AppState::Complete {
                    correction_pending = true;
                    continue;
                }
                if state.current() != state::AppState::Idle {
                    observer.phase("correct", "finish the current dictation or correction first");
                    continue;
                }
                let Some(dictation) = last_dictation.lock().unwrap().clone() else {
                    observer.phase("correct", "no dictation yet; dictate once first");
                    observer.notify("Transcrust", "Dictate once before correcting");
                    continue;
                };
                state.transition(state::AppState::Reviewing);
                let state = state.clone();
                let observer = observer.clone();
                let last = last_dictation.clone();
                spawn(async move {
                    review::correct_last(observer, state, last, dictation).await;
                });
            }
            Some(()) = async {
                match pick_signal.as_mut() {
                    Some(stream) => stream.recv().await,
                    None => std::future::pending().await,
                }
            } => {
                // The tray hides its submenu below two entries; the picker does
                // the same rather than showing a one-item list.
                if installed.len() < 2 {
                    observer.phase("pick", "only one mode installed");
                    continue;
                }
                // Spawned, not awaited: the select! loop must not be parked on
                // a picker the user walked away from. The switch itself still
                // goes through engine_request_rx below, so Idle-only, the Busy
                // notification and the watch echo are all unchanged.
                // §4 says feed `discover_modes()` labels, and the picker adds the
                // capture mode because that is the one thing about a route you
                // cannot see from the engine name — `Nemotron` is toggle-only
                // and the other three are hold. Annotation happens inside
                // `picker::pick`, and only on the `--index` path: the
                // string-match fallback must compare against unprettified
                // labels or every pick silently misses.
                let labels: Vec<(String, mode::Capture)> = installed
                    .iter()
                    .map(|mode| (mode.label.clone(), mode.capture))
                    .collect();
                let active = active_engine;
                let tx = picker_request_tx.clone();
                let observer = observer.clone();
                // Logged before the picker opens, not after it resolves. Without
                // this there is no evidence the signal arrived until the user
                // chooses — which reads exactly like a picker that never spawned.
                observer.phase("pick", "opening picker");
                spawn(async move {
                    match picker::pick(&labels, active).await {
                        Ok(Some(index)) => {
                            observer.phase("pick", &format!("chose {}", labels[index].0));
                            let _ = tx.send(index);
                        }
                        Ok(None) => observer.phase("pick", "cancelled"),
                        Err(error) => {
                            // Never crash a dictation daemon over a missing
                            // picker.
                            observer.error("pick", &error);
                            observer.notify("Transcrust", &format!("Picker unavailable: {error}"));
                        }
                    }
                });
            }
            Some(event) = hotkey_rx.recv() => {
                // On a Toggle-capture mode the physical trigger toggles instead
                // of gating: one press starts, the next stops, and the release
                // is ignored. Without this a toggle mode would stop recording
                // the instant your finger lifted, which is hold-to-talk wearing
                // a different name.
                //
                // Done as a translation here rather than in `hotkey.rs` so the
                // listener stays a dumb evdev reader and capture policy lives
                // in one place with the mode that owns it.
                let capture = if run_mode.long {
                    mode::Capture::Toggle
                } else {
                    installed[active_engine].capture
                };
                let event = if capture == mode::Capture::Toggle {
                    match event {
                        hotkey::HotkeyEvent::Pressed
                            if state.current() == state::AppState::Recording =>
                        {
                            hotkey::HotkeyEvent::Released
                        }
                        hotkey::HotkeyEvent::Released => {
                            // Not an error and not worth a log line per hold.
                            continue;
                        }
                        other => other,
                    }
                } else {
                    event
                };
                match event {
                    hotkey::HotkeyEvent::Pressed => {
                        if state.current() == state::AppState::Idle {
                            observer.phase("recording", "hotkey pressed; starting capture");
                            observer.notify("Transcrust", "Recording started");
                            state.transition(state::AppState::Recording);
                            let audio_rx = audio.start_recording();
                            if let transcription::TranscriptionService::Phonon(service) = &transcription {
                                let (pending, banked) = service.start_capture(
                                    observer.clone(), audio_rx, audio.sample_rate(), config.observe.corpus,
                                );
                                active_capture = Some(pending);
                                active_audio_rx = Some(banked);
                            } else if let transcription::TranscriptionService::Nemotron(service) = &transcription {
                                let (engine_audio, banked) = phonon::tee_capture(audio_rx, config.observe.corpus);
                                let service = service.clone();
                                let observer = observer.clone();
                                let rate = audio.sample_rate();
                                active_capture = Some(tokio::spawn(async move {
                                    service.transcribe(observer, engine_audio, rate).await
                                }));
                                active_audio_rx = Some(banked);
                            } else {
                                active_audio_rx = Some(audio_rx);
                            }
                        }
                    }
                    hotkey::HotkeyEvent::CorrectLast => { let _ = correct_tx.send(()); }
                    hotkey::HotkeyEvent::CycleMode => {
                        // Same contract as the tray radio: only when idle, and
                        // the watch channel is what tells the tray where we
                        // actually landed.
                        if installed.len() < 2 {
                            observer.phase("engine.switch", "only one mode installed");
                        } else if state.current() != state::AppState::Idle {
                            observer.phase("engine.switch", "ignored: not idle");
                            observer.notify("Transcrust", "Busy — finish the current dictation first");
                        } else {
                            let next = (active_engine + 1) % installed.len();
                            let target = &installed[next];
                            // Two modes over one model share a service; no
                            // reload, no 527 MB round trip.
                            let same_model = installed[active_engine].model.path == target.model.path;
                            let outcome = if same_model {
                                Ok(transcription.clone())
                            } else {
                                build_service(&target.model, &config).and_then(|service| {
                                    transcription.shutdown()?;
                                    Ok(service)
                                })
                            };
                            match outcome {
                                Ok(service) => {
                                    transcription = service;
                                    active_engine = next;
                                    let _ = active_engine_tx.send(active_engine);
                                    observer.phase("engine.switch", &format!("active: {}", target.label));
                                    observer.notify("Transcrust", &format!("Mode: {}", target.label));
                                }
                                Err(e) => {
                                    observer.error("engine.switch", &e);
                                    let _ = active_engine_tx.send(active_engine);
                                }
                            }
                        }
                    }
                    hotkey::HotkeyEvent::Released => {
                        if state.current() == state::AppState::Recording {
                            observer.phase("recording", "hotkey released; stopping capture");
                            audio.stop_recording();
                            state.transition(state::AppState::Transcribing);

                            let Some(audio_rx) = active_audio_rx.take() else {
                                observer.error("recording", "release seen without active audio receiver");
                                state.transition(state::AppState::Error);
                                tokio::time::sleep(std::time::Duration::from_secs(2)).await;
                                state.transition(state::AppState::Idle);
                                continue;
                            };

                            let sample_rate = audio.sample_rate();
                            let audio_secs = audio.captured_secs();
                            let state = state.clone();
                            let output_cfg = config.output.clone();
                            let profile = installed[active_engine].profile;
                            let mode_label = installed[active_engine].label.clone();
                            let engine_name = installed[active_engine].model.kind.display_name().to_string();
                            let corpus_enabled = config.observe.corpus;
                            let last_dictation = last_dictation.clone();
                            let decision = decision.clone();
                            let transcription = transcription.clone();
                            let observer = observer.clone();
                            let pending_capture = active_capture.take();

                            spawn(async move {
                                run_transcription_pipeline(
                                    observer,
                                    transcription,
                                    audio_rx,
                                    sample_rate,
                                    audio_secs,
                                    output_cfg,
                                    profile,
                                    mode_label,
                                    engine_name,
                                    corpus_enabled,
                                    run_mode.long,
                                    decision,
                                    last_dictation,
                                    state,
                                    pending_capture,
                                ).await;
                            });
                        }
                    }
                }
            }
            Some(requested) = engine_request_rx.recv() => {
                // Refuse mid-utterance: swapping the service under a running job
                // would strand the audio receiver the worker is draining.
                // The tray moves its radio optimistically, so every path that
                // declines the switch has to put it back or the menu will claim
                // an engine that was never loaded.
                if state.current() != state::AppState::Idle {
                    observer.phase("engine.switch", "ignored: not idle");
                    observer.notify("Transcrust", "Busy — finish the current dictation first");
                    let _ = active_engine_tx.send(active_engine);
                    continue;
                }
                let Some(target) = installed.get(requested) else {
                    observer.error("engine.switch", &format!("no model at index {requested}"));
                    let _ = active_engine_tx.send(active_engine);
                    continue;
                };
                if requested == active_engine {
                    continue;
                }
                observer.phase("engine.switch", &format!("switching to {}", target.label));
                let same_model = installed[active_engine].model.path == target.model.path;
                let outcome = if same_model {
                    Ok(transcription.clone())
                } else {
                    build_service(&target.model, &config).and_then(|service| {
                        transcription.shutdown()?;
                        Ok(service)
                    })
                };
                match outcome {
                    Ok(service) => {
                        transcription = service;
                        active_engine = requested;
                        let _ = active_engine_tx.send(active_engine);
                        observer.phase("engine.switch", &format!("active: {}", target.label));
                        observer.notify("Transcrust", &format!("Engine: {}", target.label));
                    }
                    Err(e) => {
                        observer.error("engine.switch", &e);
                        // Put the radio back on the model that is really loaded.
                        let _ = active_engine_tx.send(active_engine);
                    }
                }
            }
            _ = tokio::signal::ctrl_c() => {
                observer.phase("shutdown", "received ctrl-c");
                break;
            }
        }
    }
}

fn build_service(
    model: &model::InstalledModel,
    config: &config::Config,
) -> Result<transcription::TranscriptionService, String> {
    transcription::TranscriptionService::new(
        model.path.to_string_lossy().into_owned(),
        model.kind,
        config.observe.idle_timeout_secs,
    )
}

/// Feed a long capture through the engine one window at a time.
///
/// The same windowing `--wav` uses, against the same seam, so the two paths
/// cannot drift: `wav::plan_windows` cuts at the quietest 20 ms frame near each
/// 60 s boundary, and each window goes to the engine as its own job. Windows
/// tile exactly — no sample dropped, none heard twice — which is pinned by
/// `wav.rs`'s own tests.
async fn transcribe_windowed(
    observer: &observe::Observer,
    transcription: &transcription::TranscriptionService,
    samples: &[f32],
    sample_rate: u32,
) -> Result<String, String> {
    let windows = wav::plan_windows(samples.len(), sample_rate, |from, to| {
        samples[from..to].iter().map(|s| s * s).sum::<f32>()
    });
    observer.phase(
        "transcription",
        &format!("{} window(s) to transcribe", windows.len()),
    );

    let mut parts: Vec<String> = Vec::new();
    for (index, window) in windows.iter().enumerate() {
        let (tx, rx) = std::sync::mpsc::channel();
        // One chunk then drop is what the live capture path looks like to the
        // worker once recording has stopped.
        tx.send(samples[window.start..window.end].to_vec())
            .map_err(|_| "engine receiver closed".to_string())?;
        drop(tx);

        let text = transcription
            .transcribe(observer.clone(), rx, sample_rate)
            .await?;
        observer.phase(
            "transcription",
            &format!("window {}/{} done", index + 1, windows.len()),
        );
        let trimmed = text.trim();
        if !trimmed.is_empty() {
            parts.push(trimmed.to_string());
        }
    }

    Ok(parts.join(" "))
}

async fn run_transcription_pipeline(
    observer: observe::Observer,
    transcription: transcription::TranscriptionService,
    audio_rx: std::sync::mpsc::Receiver<Vec<f32>>,
    sample_rate: u32,
    audio_secs: f32,
    output_cfg: config::OutputConfig,
    profile: mode::Profile,
    mode_label: String,
    engine_name: String,
    corpus_enabled: bool,
    long_form: bool,
    decision: Option<Arc<decision::Decision>>,
    last_dictation: Arc<std::sync::Mutex<Option<correction::Dictation>>>,
    state: Arc<state::StateMachine>,
    pending_capture: Option<tokio::task::JoinHandle<Result<String, String>>>,
) {
    observer.phase(
        "transcription",
        &format!("starting {} transcription", transcription.name()),
    );

    // Streaming engines already received their live chunks; this receiver
    // holds the corpus copy. Batch engines retain their release-time path.
    let (audio_rx, banked) = if corpus_enabled {
        let mut samples: Vec<f32> = Vec::new();
        while let Ok(chunk) = audio_rx.recv() {
            samples.extend_from_slice(&chunk);
        }
        let (tx, rx) = std::sync::mpsc::channel();
        let _ = tx.send(samples.clone());
        drop(tx);
        (rx, Some(samples))
    } else {
        (audio_rx, None)
    };

    let started = std::time::Instant::now();

    // Long mode drains and windows; the default path is left exactly as it was.
    //
    // Two ceilings sit between a toggle-length dictation and a transcript, and
    // both are invisible until you cross them:
    //
    //  * the engine's own 45 s budget, which at Parakeet's ~0.2 RTF is spent by
    //    about 225 s of speech, and
    //  * Parakeet's encoder, which past roughly five minutes does not slow down
    //    but *throws* — `2501 by 7501`, a positional table meeting a longer
    //    sequence.
    //
    // `wav.rs` already solved this for files: cut at the quietest frame near
    // each 60 s boundary and feed the seam one window at a time. Reusing it here
    // means a two-minute dictation and a two-minute WAV take the same path.
    // A streaming engine must not be windowed and must not have its audio
    // pre-drained, so `--long` selects the windowed path only for the engines
    // that actually want it. See `TranscriptionService::windows_long_captures`.
    let windowed = long_form && transcription.windows_long_captures();
    let result = if windowed {
        let mut samples: Vec<f32> = Vec::new();
        while let Ok(chunk) = audio_rx.recv() {
            samples.extend_from_slice(&chunk);
        }
        let seconds = samples.len() as f64 / sample_rate.max(1) as f64;
        // Scale the ceiling with the work rather than removing it: a hung engine
        // should still surrender. Generous, because the point is not to abort a
        // dictation the user cannot re-record.
        let budget = std::time::Duration::from_secs_f64((seconds * 2.0).max(45.0));
        observer.phase(
            "transcription",
            &format!(
                "long mode: {seconds:.0}s captured, {}s budget",
                budget.as_secs()
            ),
        );
        match tokio::time::timeout(
            budget,
            transcribe_windowed(&observer, &transcription, &samples, sample_rate),
        )
        .await
        {
            Ok(result) => result,
            Err(_) => {
                observer.error(
                    "transcription",
                    &format!("timed out after {}s", budget.as_secs()),
                );
                state.transition(state::AppState::Error);
                tokio::time::sleep(std::time::Duration::from_secs(2)).await;
                state.transition(state::AppState::Idle);
                return;
            }
        }
    } else {
        // The ceiling is the engine's, not a global constant: VibeVoice decodes
        // at roughly real time and 45s would abort any dictation over a minute.
        //
        // A toggled streaming capture is unbounded by design — the user decides
        // when to stop — so a wall-clock ceiling on the whole job would be
        // measuring how long they chose to talk. The engine does its work
        // *during* the capture, so the ceiling here only has to be generous
        // enough never to abort a dictation that cannot be re-recorded.
        let budget = if long_form {
            std::time::Duration::from_secs(3600)
        } else {
            transcription.timeout()
        };
        let infer = async {
            if let Some(pending) = pending_capture {
                pending
                    .await
                    .map_err(|e| format!("Streaming capture task: {e}"))?
            } else {
                transcription
                    .transcribe(observer.clone(), audio_rx, sample_rate)
                    .await
            }
        };
        match tokio::time::timeout(budget, infer).await {
            Ok(result) => result,
            Err(_) => {
                observer.error(
                    "transcription",
                    &format!("timed out after {}s", budget.as_secs()),
                );
                state.transition(state::AppState::Error);
                tokio::time::sleep(std::time::Duration::from_secs(2)).await;
                state.transition(state::AppState::Idle);
                return;
            }
        }
    };

    let transcribe_secs = started.elapsed().as_secs_f32();

    match result {
        Ok(text) if !text.is_empty() => {
            observer.sample("transcription.raw", &text);
            // The profile runs before the shared seam, per the post-processing
            // contract: anything engine- or mode-specific belongs here, not
            // inside fix_transcription.
            let shaped = mode::apply_profile(profile, &text);
            if shaped != text {
                observer.sample("transcription.profile", &shaped);
            }
            let fixed = postprocess::fix_transcription(&shaped);
            observer.sample("transcription.postprocess", &fixed);

            // Long mode only, and last in the chain.
            //
            // Order was settled by measurement: the deterministic passes run
            // first so s1-mini is repairing prose rather than guessing at it.
            // Fed *raw* Granite it invented a clause that was never spoken; fed
            // the same text after `Profile::Long`, it left the awkward stretch
            // verbatim. Running last also means nothing downstream can be
            // starved by it, which was Harper's failure mode.
            //
            // `polish` degrades to the input on every error, so a missing model
            // costs the improvement and never the dictation.
            let fixed = if long_form {
                normalise::polish(&observer, &fixed, normalise::Style::default())
            } else {
                fixed
            };
            let (fixed, mut dec_audit) = if let Some(decision) = &decision {
                let outcome = decision.adjudicate(&fixed, &observer).await;
                observer.sample("transcription.dec", &outcome.text);
                (outcome.text, Some(outcome.audit))
            } else {
                (fixed, None)
            };
            let wait_secs = started.elapsed().as_secs_f32();
            state.transition(state::AppState::Injecting);
            observer.phase("inject", "injecting transcript");

            let mut record = correction::Dictation {
                id: corpus::take_id(),
                raw: text.clone(),
                delivered: fixed.clone(),
                corrected: None,
                buffer_text: fixed.clone(),
                mode: mode_label.clone(),
                audio_secs,
                wait_secs,
                replaceable: false,
            };
            // Retain the take before desktop automation. A typing failure or
            // interrupted injection must not discard replay audio/state.
            if let Some(samples) = banked.as_ref() {
                bank(
                    &observer,
                    samples,
                    sample_rate,
                    &mode_label,
                    &engine_name,
                    &text,
                    &fixed,
                    transcribe_secs,
                    &record.id,
                );
            }
            if let Err(error) = review::save_last(&record) {
                observer.error("correct.save", &error);
            }
            *last_dictation.lock().unwrap() = Some(record.clone());
            let mut typed = output_cfg.wtype;
            match inject::inject_text(&fixed, &output_cfg).await {
                // A method that was asked for and failed is reported even when
                // another one carried the transcript, and notified as well as
                // logged — the whole failure mode here was being invisible while
                // the clipboard quietly absorbed it.
                Ok(warnings) => {
                    typed &= !warnings.iter().any(|w| w.starts_with("typing failed"));
                    for warning in &warnings {
                        observer.error("inject", warning);
                    }
                    if !warnings.is_empty() {
                        observer.notify(
                            "Transcrust: not typed",
                            "Transcript is on the clipboard. See the log for why typing failed.",
                        );
                    }
                }
                Err(e) => {
                    if let Some(mut audit) = dec_audit.take() {
                        audit["mode"] = serde_json::json!(mode_label);
                        audit["injection_error"] = serde_json::json!(e);
                        decision::log_delivery(
                            &observer,
                            &text,
                            &fixed,
                            transcribe_secs,
                            wait_secs,
                            audit,
                        );
                    }
                    if let Err(error) = review::save_last(&record) {
                        observer.error("correct.save", &error);
                    }
                    *last_dictation.lock().unwrap() = Some(record);
                    observer.error("inject", &e);
                    state.transition(state::AppState::Error);
                    tokio::time::sleep(std::time::Duration::from_secs(2)).await;
                    state.transition(state::AppState::Idle);
                    return;
                }
            }

            if let Some(mut audit) = dec_audit.take() {
                audit["mode"] = serde_json::json!(mode_label);
                audit["typed"] = serde_json::json!(typed);
                decision::log_delivery(&observer, &text, &fixed, transcribe_secs, wait_secs, audit);
            }
            record.replaceable = typed;
            if let Err(e) = review::save_last(&record) {
                observer.error("correct.save", &e);
            }
            *last_dictation.lock().unwrap() = Some(record);
            observer.notify(
                "Transcrust",
                &format!("Injected: {}", fixed.chars().take(60).collect::<String>()),
            );
            observer.phase("inject", "inject complete");
            state.transition(state::AppState::Complete);
            tokio::time::sleep(std::time::Duration::from_millis(850)).await;
            state.transition(state::AppState::Idle);
        }
        Ok(_) => {
            if let Some(samples) = banked {
                bank(
                    &observer,
                    &samples,
                    sample_rate,
                    &mode_label,
                    &engine_name,
                    "",
                    "",
                    transcribe_secs,
                    &corpus::take_id(),
                );
            }
            observer.phase("transcription", "empty transcript");
            observer.notify("Transcrust", "Empty transcript");
            state.transition(state::AppState::Idle);
        }
        Err(e) => {
            if let Some(samples) = banked {
                bank(
                    &observer,
                    &samples,
                    sample_rate,
                    &mode_label,
                    &engine_name,
                    "",
                    "",
                    transcribe_secs,
                    &corpus::take_id(),
                );
            }
            observer.error("transcription", &e);
            state.transition(state::AppState::Error);
            tokio::time::sleep(std::time::Duration::from_secs(2)).await;
            state.transition(state::AppState::Idle);
        }
    }
}

/// Run every installed engine over the same recordings and print what each one
/// cost.
///
/// This goes through `TranscriptionService::transcribe`, the same call the
/// hotkey path makes, so the numbers include resampling and the shared
/// post-processing — not just the ONNX graph.
///
/// Load is timed separately because it is paid once per engine, not once per
/// utterance. The workers load lazily on their first job, so each engine gets a
/// throwaway half-second of silence first; that call is the load measurement,
/// and every clip after it is warm.
async fn run_bench(paths: &[std::path::PathBuf]) {
    const WARMUP_RATE: u32 = 48_000;

    let config = config::load();
    let observer = observe::Observer::new(config.observe.sample_chars, false, false)
        .expect("Failed to initialize bench observer");
    // Modes, not models: `Granite — Long` is the same directory with a
    // different profile, so the switchable unit carries both.
    let installed = mode::discover_modes(config.model.path.as_deref());
    if installed.is_empty() {
        eprintln!("No supported ASR model found");
        std::process::exit(1);
    }

    let mut clips = Vec::new();
    for path in paths {
        match audio::read_wav_mono(path) {
            Ok((samples, rate)) => clips.push((path.clone(), samples, rate)),
            Err(error) => {
                eprintln!("{error}");
                std::process::exit(1);
            }
        }
    }

    async fn feed(
        service: &transcription::TranscriptionService,
        observer: &observe::Observer,
        samples: &[f32],
        rate: u32,
    ) -> (Result<String, String>, std::time::Duration) {
        let (tx, rx) = std::sync::mpsc::channel();
        // The live path streams chunks from the capture thread and the worker
        // drains until the sender drops; one chunk then drop reproduces that.
        tx.send(samples.to_vec()).expect("bench receiver is alive");
        drop(tx);
        let started = std::time::Instant::now();
        let result = service.transcribe(observer.clone(), rx, rate).await;
        (result, started.elapsed())
    }

    println!(
        "{:<46} {:>8} {:>10} {:>7}",
        "engine / clip", "audio", "wall", "RTF"
    );
    for found in &installed {
        let service = match build_service(&found.model, &config) {
            Ok(service) => service,
            Err(error) => {
                println!("{:<46} {error}", found.label);
                continue;
            }
        };

        let silence = vec![0.0f32; WARMUP_RATE as usize / 2];
        let (_, load) = feed(&service, &observer, &silence, WARMUP_RATE).await;
        println!(
            "{:<46} {:>8} {:>9.2}s {:>7}",
            format!("{} / cold load", found.label),
            "-",
            load.as_secs_f64(),
            "-"
        );

        for (path, samples, rate) in &clips {
            let (result, elapsed) = feed(&service, &observer, samples, *rate).await;
            let seconds = samples.len() as f64 / *rate as f64;
            let name = path
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_default();
            match result {
                Ok(text) => {
                    println!(
                        "{:<46} {:>7.2}s {:>9.2}s {:>7.2}",
                        format!("{} / {name}", found.label),
                        seconds,
                        elapsed.as_secs_f64(),
                        elapsed.as_secs_f64() / seconds
                    );
                    println!("      {:?}", postprocess::fix_transcription(&text));
                }
                Err(error) => println!("{:<46} {error}", format!("{} / {name}", found.label)),
            }
        }
    }

    bench_direct_driver(&installed, &clips);
}

/// The fourth row: Parakeet driven through `ort` directly instead of through
/// the `parakeet-rs` crate.
///
/// `parakeet_ort.rs` has existed, passing its own tests, with nothing calling it
/// but `--parakeet-direct`. Its kill criterion — *more than 15% slower than the
/// crate and you profile before proceeding* — was written and never evaluated,
/// which is why it sits here rather than in a doc: the comparison has to be on
/// the same clips, in the same run, next to the number it is judged against.
///
/// It bypasses `TranscriptionService` on purpose. The whole question is what the
/// crate boundary costs, so routing this through the seam the crate sits behind
/// would measure nothing.
fn bench_direct_driver(installed: &[mode::Mode], clips: &[(std::path::PathBuf, Vec<f32>, u32)]) {
    let Some(parakeet) = installed
        .iter()
        .find(|mode| mode.model.kind == model::ModelKind::Parakeet)
    else {
        return;
    };
    let dir = parakeet.model.path.as_path();
    if model::parakeet_direct_graphs(dir).is_none() {
        println!(
            "{:<46} needs nemo128.onnx alongside the encoder and joint",
            "Parakeet direct (ort) / unavailable"
        );
        return;
    }

    let label = "Parakeet direct (ort)";
    let started = std::time::Instant::now();
    let mut model = match parakeet_ort::LoadedParakeet::load(dir) {
        Ok(model) => model,
        Err(error) => {
            println!("{:<46} {error}", format!("{label} / load"));
            return;
        }
    };
    println!(
        "{:<46} {:>8} {:>9.2}s {:>7}",
        format!("{label} / cold load"),
        "-",
        started.elapsed().as_secs_f64(),
        "-"
    );

    for (path, samples, rate) in clips {
        // The crate resamples internally; this driver does not, so match what
        // the live path would hand it rather than measuring a resample twice.
        let audio = audio::resample_to_16k(samples, *rate);
        let seconds = samples.len() as f64 / *rate as f64;
        let name = path
            .file_name()
            .map(|n| n.to_string_lossy().into_owned())
            .unwrap_or_default();

        let started = std::time::Instant::now();
        match model.transcribe(&audio) {
            Ok(decoded) => {
                let elapsed = started.elapsed();
                println!(
                    "{:<46} {:>7.2}s {:>9.2}s {:>7.2}",
                    format!("{label} / {name}"),
                    seconds,
                    elapsed.as_secs_f64(),
                    elapsed.as_secs_f64() / seconds
                );
                println!("      {:?}", postprocess::fix_transcription(&decoded.text));
                // The signal the crate throws away, and the reason this driver
                // exists at all. Anything below the gate is what D.0 would
                // surface to the user instead of making them read the line.
                let vocab = model.vocabulary();
                let low: Vec<String> = decoded
                    .word_confidences(vocab)
                    .into_iter()
                    .filter(|(_, confidence)| *confidence < 0.75)
                    .map(|(word, confidence)| format!("{word} {confidence:.2}"))
                    .collect();
                if low.is_empty() {
                    println!("      confidence: every word above 0.75");
                } else {
                    println!("      below 0.75: {}", low.join(", "));
                }
            }
            Err(error) => println!("{:<46} {error}", format!("{label} / {name}")),
        }
    }
}

#[allow(clippy::too_many_arguments)]
fn bank(
    observer: &observe::Observer,
    samples: &[f32],
    sample_rate: u32,
    mode_label: &str,
    engine_name: &str,
    raw: &str,
    injected: &str,
    transcribe_secs: f32,
    id: &str,
) {
    let entry = corpus::Entry {
        recorded: id.to_string(),
        mode: mode_label.to_string(),
        engine: engine_name.to_string(),
        device_sample_rate: sample_rate,
        duration_secs: corpus::duration_of(samples.len(), sample_rate).as_secs_f32(),
        raw: raw.to_string(),
        injected: injected.to_string(),
        transcribe_secs,
        reference: None,
    };
    match corpus::save(samples, sample_rate, &entry) {
        Ok(path) => observer.phase(
            "corpus",
            &format!(
                "banked {} ({:.1}s) — fill `reference` in the .json if this one came out wrong",
                path.display(),
                entry.duration_secs
            ),
        ),
        Err(error) => observer.error("corpus", &error),
    }
}

/// Record one clip into the corpus directory, with a per-second status line.
/// Enter stops it. No transcription, no model load.
async fn run_record() {
    let capture = match audio::AudioCapture::new(config::load().audio.device.as_deref()) {
        Ok(capture) => capture,
        Err(error) => {
            eprintln!("{error}");
            std::process::exit(1);
        }
    };
    let sample_rate = capture.sample_rate();
    println!("Recording at {sample_rate} Hz mono (channel 0 of the device).");
    println!("Press Enter to stop.");

    let rx = capture.start_recording();
    let started = std::time::Instant::now();

    // stdin read has to be off the async runtime; a blocking task is the
    // supported way to park a thread on it.
    let stop = tokio::task::spawn_blocking(|| {
        let mut line = String::new();
        let _ = std::io::stdin().read_line(&mut line);
    });
    tokio::pin!(stop);

    let mut ticker = tokio::time::interval(std::time::Duration::from_secs(1));
    loop {
        tokio::select! {
            _ = &mut stop => break,
            _ = ticker.tick() => {
                print!("\r  ● recording  {}   ", corpus::clock(started.elapsed()));
                use std::io::Write;
                let _ = std::io::stdout().flush();
            }
        }
    }
    capture.stop_recording();

    let mut samples = Vec::new();
    while let Ok(chunk) = rx.recv() {
        samples.extend_from_slice(&chunk);
    }
    let duration = corpus::duration_of(samples.len(), sample_rate);

    if let Err(error) = std::fs::create_dir_all(corpus::dir()) {
        eprintln!("\nfailed to create corpus dir: {error}");
        std::process::exit(1);
    }
    let path = corpus::dir().join(format!("{}.wav", corpus::stamp()));
    match corpus::write_wav(&path, &samples, sample_rate) {
        Ok(()) => println!(
            "\r  ✓ saved  {}  ({}, {} samples)      ",
            path.display(),
            corpus::clock(duration),
            samples.len()
        ),
        Err(error) => {
            eprintln!("\n{error}");
            std::process::exit(1);
        }
    }
}

fn run_doctor() {
    let config = config::load();
    println!("Config path: {}", config::config_path().display());
    println!(
        "Model override: {}",
        config.model.path.as_deref().unwrap_or("<auto>")
    );
    let resolved = model::find_model_path(config.model.path.as_deref());
    match &resolved {
        Some(path) => println!("Resolved model: {}", path.display()),
        None => println!("Resolved model: <missing>"),
    }
    match resolved.as_deref().and_then(model::model_kind) {
        Some(model::ModelKind::Parakeet) => println!("Engine: Parakeet TDT"),
        Some(model::ModelKind::Granite) => println!("Engine: Granite Speech 5 TurboCTC"),
        Some(model::ModelKind::Nemotron) => println!("Engine: Nemotron Speech Streaming EN"),
        Some(model::ModelKind::Phonon) => println!("Engine: Phonon 2.5 English (native Rust)"),
        None => println!("Engine: <none>"),
    }
    println!("Search paths:");
    for path in model::explain_search_paths() {
        println!("  {path}");
    }
    // Same list, same order, that the tray's Engine submenu offers. Modes, not
    // models: a `— Long` entry is the same directory with a repair profile.
    let modes = mode::discover_modes(config.model.path.as_deref());
    println!("Modes ({}):", modes.len());
    for (index, found) in modes.iter().enumerate() {
        let marker = if index == 0 { "*" } else { " " };
        let profile = match found.profile {
            mode::Profile::Raw => "raw",
            mode::Profile::Long => "long-form repair",
        };
        let capture = match found.capture {
            mode::Capture::Hold => "hold",
            mode::Capture::Toggle => "toggle",
        };
        println!(
            "  {marker} {} [{profile}, {capture}] — {}",
            found.label,
            found.model.path.display()
        );
    }
    if modes.len() < 2 {
        println!("  (tray Engine switcher appears once two or more are installed)");
    }
    println!("Correction: `transcrust --correct` or tray → Correct last dictation");
    println!(
        "Correction chord: {}",
        config
            .hotkey
            .correct_chord
            .as_deref()
            .unwrap_or("unbound (use compositor or --correct-chord)")
    );
    // The picker is optional: absent fuzzel costs `--pick` and nothing else.
    if picker::is_available() {
        println!("Mode picker: fuzzel found — bind `transcrust --pick` in rc.xml");
    } else {
        println!("Mode picker: fuzzel NOT on PATH — `transcrust --pick` will log and continue");
    }
    match resolved.as_deref() {
        Some(path) if model::has_parakeet_direct(path) => {
            println!("Parakeet direct drive: available (nemo128 present)")
        }
        Some(_) => println!(
            "Parakeet direct drive: unavailable (needs nemo128.onnx; see --parakeet-direct)"
        ),
        None => {}
    }
    // The push-to-talk binding, and whether it can leak into your document.
    // Resolved the same way the listener resolves it, so this reports the
    // binding actually in force rather than the fields it was written in.
    let binding = hotkey::resolve_binding(&config.hotkey);
    let (bound_modifiers, bound_key) = match &binding {
        Ok(pair) => pair.clone(),
        Err(error) => {
            println!("Hotkey: INVALID — {error}");
            println!("  transcrust will refuse to start until this is fixed.");
            (Vec::new(), String::new())
        }
    };
    if binding.is_ok() {
        let mut parts = bound_modifiers.clone();
        parts.push(bound_key.clone());
        // Capture belongs to the mode, so the same trigger holds on Parakeet
        // and Granite and toggles on Nemotron. Saying only "hold to talk" here
        // described half the modes.
        println!(
            "Hotkey: {} (holds on hold modes, toggles on toggle modes — see Modes above)",
            parts.join("+")
        );
        if config.hotkey.grab {
            println!("  Grab: on — keyboard is held exclusively for the duration of the press");
        }
    }
    if binding.is_ok() && !hotkey::is_silent_key(&bound_key) {
        println!("  ⚠ trigger \"{bound_key}\" produces a character.");
        if config.hotkey.grab {
            println!("    grab is on, so the auto-repeat is suppressed — but the first press");
            println!("    reaches the focused window before the grab takes effect, so expect");
            println!("    one stray keystroke per hold.");
        } else {
            println!("    transcrust reads evdev passively and does not grab the keyboard, so");
            println!("    every press and auto-repeat reaches the focused window for the whole");
            println!("    hold. Set hotkey.grab = true to stop the repeat, or pick a silent key.");
        }
        println!("    Silent triggers: any modifier, F13-F20, Pause, ScrollLock, Print.");
    }
    match (
        config.hotkey.mode_key.as_deref(),
        config.hotkey.mode_modifiers.as_slice(),
    ) {
        (Some(key), mods) if !mods.is_empty() => {
            println!("Mode toggle: {}+{key}", mods.join("+"))
        }
        (Some(key), _) => println!("Mode toggle: {key}"),
        (None, _) => println!("Mode toggle: <unbound> (set hotkey.mode_key to enable)"),
    }
    println!(
        "Preferred Parakeet model dir: {}",
        model::preferred_parakeet_model_dir().display()
    );
    println!("Required Parakeet files:");
    for file in model::required_parakeet_files() {
        println!("  {file}");
    }
    println!("Required Granite files:");
    for file in model::required_granite_files() {
        println!("  {file}");
    }
    // The correction/vocabulary leg is engine-agnostic: both engines return raw
    // text and main.rs runs postprocess::fix_transcription on it exactly once.
    println!("Post-processing: shared by all engines (postprocess::fix_transcription)");
    let vocab_path = decision::vocab_path();
    println!(
        "Shared vocabulary for --dec: {}{}",
        vocab_path.display(),
        if vocab_path.is_file() { "" } else { " (absent)" }
    );
    // Dragon mechanism 7: fail loudly on bad input instead of quietly
    // transcribing mush. The resampler defect A.1 fixed went unnoticed for
    // months because nothing was watching this path, so the response is
    // measured here rather than asserted.
    println!("Audio path:");
    match audio::default_input_summary(config.audio.device.as_deref()) {
        Ok((name, rate, channels)) => {
            println!("  Device: {name} @ {rate} Hz, {channels}ch");
            if channels > 1 {
                println!("  Downmix: channel 0 only (capture does not sum channels)");
            }
            if rate == 16_000 {
                println!("  Resample: none needed — device is already at 16 kHz");
            } else {
                println!("  Resample: {rate} -> 16000, band-limited polyphase sinc");
                let response = audio::resampler_response(rate, 16_000);
                if response.is_empty() {
                    println!("    (no probe frequency aliases at this rate)");
                }
                for (probe, db, folds) in response {
                    let verdict = if db <= -40.0 { "ok" } else { "LEAKS" };
                    println!(
                        "    {:>6.0} Hz  {:>7.1} dB  would fold onto {:>5.0} Hz  {verdict}",
                        probe, db, folds
                    );
                }
            }
        }
        Err(error) => println!("  Device: unavailable ({error})"),
    }
    println!("  Clipping: not measurable here — record a clip with --record and check levels");

    println!("Quit pid file: {}", control::pid_file_path().display());
    let mut typing_available = false;
    for cmd in ["wtype", "dotool", "notify-send"] {
        let found = std::process::Command::new("sh")
            .arg("-lc")
            .arg(format!("command -v {cmd} >/dev/null"))
            .status()
            .map(|s| s.success())
            .unwrap_or(false);
        if found && (cmd == "wtype" || cmd == "dotool") {
            typing_available = true;
        }
        println!("Command {cmd}: {}", if found { "yes" } else { "no" });
    }
    // The failure this catches is silent by construction: clipboard output is an
    // in-process library call that essentially always succeeds, so with no typing
    // tool the transcript still lands on the clipboard and nothing is typed.
    if config.output.wtype && !typing_available {
        println!("  ⚠ output.wtype is on but neither wtype nor dotool is on PATH.");
        println!("    Transcripts will reach the clipboard and never be typed.");
        println!("    Both live in the nix devShell: run via 'nix develop -c ...',");
        println!("    or use the wrapped install rather than ./target/release/transcrust.");
    }
}

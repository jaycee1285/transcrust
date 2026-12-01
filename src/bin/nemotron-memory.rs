//! ASR-only RSS gate through the production core, with the desktop allocator.
use serde_json::{json, Value};
use std::{
    fs,
    path::Path,
    time::{Duration, Instant},
};
use transcrust_core::{
    audio,
    nemotron::{Nemotron, Tuning},
};

#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

unsafe extern "C" {
    fn mi_collect(force: bool);
}

fn ort_version() -> String {
    unsafe { std::ffi::CStr::from_ptr(((*ort::sys::OrtGetApiBase()).GetVersionString)()) }
        .to_string_lossy()
        .into_owned()
}

fn memory() -> Result<Value, String> {
    let status = fs::read_to_string("/proc/self/status").map_err(|e| e.to_string())?;
    let smaps = fs::read_to_string("/proc/self/smaps_rollup").map_err(|e| e.to_string())?;
    let field = |text: &str, key: &str| -> Result<u64, String> {
        let value = text
            .lines()
            .find_map(|line| line.strip_prefix(key))
            .ok_or_else(|| format!("missing memory field {key}"))?;
        let mut parts = value.split_whitespace();
        let number = parts
            .next()
            .ok_or_else(|| format!("missing memory value {key}"))?
            .parse::<u64>()
            .map_err(|e| e.to_string())?;
        if parts.next() != Some("kB") {
            return Err(format!("unexpected memory unit for {key}"));
        }
        number
            .checked_mul(1024)
            .ok_or_else(|| format!("memory counter overflow {key}"))
    };
    Ok(
        json!({"rss_bytes":field(&smaps,"Rss:")?, "pss_bytes":field(&smaps,"Pss:")?,
        "vm_rss_bytes":field(&status,"VmRSS:")?, "peak_rss_bytes":field(&status,"VmHWM:")?,
        "swap_bytes":field(&status,"VmSwap:")?, "smaps_swap_bytes":field(&smaps,"Swap:")?}),
    )
}

fn decode(model: &mut Nemotron, wav: &Path, seconds: f64) -> Result<(String, usize), String> {
    let (mut samples, rate) = audio::read_wav_mono(wav)?;
    if seconds > 0.0 {
        samples.truncate((seconds * rate as f64) as usize);
    }
    let mut resampler = audio::StreamingResampler::new(rate, 16_000);
    let mut frontend = model.streaming_frontend()?;
    let mut state = model.stream_begin();
    for piece in samples.chunks((rate / 10) as usize) {
        if let Some(mel) = frontend.push(&resampler.push(piece))? {
            model.stream_push(&mut state, &mel)?;
        }
    }
    if let Some(mel) = frontend.push(&resampler.finish())? {
        model.stream_push(&mut state, &mel)?;
    }
    if let Some(mel) = frontend.finish()? {
        model.stream_push(&mut state, &mel)?;
    }
    model.stream_finish(&mut state)
}

fn kernel_probe(model: &str, output: &Path) -> Result<(), String> {
    use ort::{
        session::Session,
        value::{TensorRef, ValueType},
    };
    transcrust_core::init_ort_default();
    let mut session = Session::builder()
        .map_err(|e| e.to_string())?
        .with_intra_threads(4)
        .map_err(|e| e.to_string())?
        .with_prepacking(false)
        .map_err(|e| e.to_string())?
        .with_memory_pattern(false)
        .map_err(|e| e.to_string())?
        .with_execution_providers([ort::ep::CPU::default().with_arena_allocator(false).build()])
        .map_err(|e| e.to_string())?
        .commit_from_file(model)
        .map_err(|e| e.to_string())?;
    let dims: Vec<usize> = match session.inputs()[0].dtype() {
        ValueType::Tensor { shape, .. } => {
            shape.iter().map(|n| usize::try_from(*n).unwrap()).collect()
        }
        _ => return Err("kernel input must be a tensor".into()),
    };
    let values = (0..dims.iter().product::<usize>())
        .map(|i| ((i as f32) * 0.037).sin())
        .collect();
    let input = ndarray::ArrayD::from_shape_vec(ndarray::IxDyn(&dims), values)
        .map_err(|e| e.to_string())?;
    let outputs = session
        .run(ort::inputs!["a" => TensorRef::from_array_view(&input).map_err(|e|e.to_string())?])
        .map_err(|e| e.to_string())?;
    let read = |name: &str| -> Result<Vec<f32>, String> {
        outputs[name]
            .try_extract_tensor::<f32>()
            .map(|(_, d)| d.to_vec())
            .map_err(|e| e.to_string())
    };
    let dynamic = read("dynamic")?;
    let static_q4 = read("static")?;
    let reference = read("reference")?;
    let source = read("source")?;
    let compare = |actual: &[f32], expected: &[f32]| {
        let mut error = 0f64;
        let mut norm = 0f64;
        let mut max = 0f64;
        for (a, b) in actual.iter().zip(expected) {
            let d = *a as f64 - *b as f64;
            error += d * d;
            norm += (*b as f64).powi(2);
            max = max.max(d.abs());
        }
        json!({"relative_rms":(error/norm.max(1e-30)).sqrt(),"max_abs":max,"bit_identical":actual.iter().zip(expected).all(|(a,b)|a.to_bits()==b.to_bits())})
    };
    let report = json!({"ort_build":ort::info(),"ort_version":ort_version(),"model":model,"shape":dims,
        "dynamic_vs_static_q4":compare(&dynamic,&static_q4),"dynamic_vs_quantized_weight_reference":compare(&dynamic,&reference),
        "dynamic_vs_source_q4_reference":compare(&dynamic,&source),"memory":memory()?,"complete":true});
    fs::write(output, serde_json::to_vec_pretty(&report).unwrap()).map_err(|e| e.to_string())?;
    println!("{}", report);
    Ok(())
}

fn main() -> Result<(), String> {
    let a: Vec<_> = std::env::args().skip(1).collect();
    if a.first().is_some_and(|v| v == "--kernel") {
        if a.len() != 3 {
            return Err("--kernel MODEL.onnx OUT.json".into());
        }
        return kernel_probe(&a[1], Path::new(&a[2]));
    }
    if a.len() < 4 {
        return Err(
            "MODEL WAV OUT.json baseline|lowmem|prepacklowmem|noprepack|noarena [seconds=10] [cycles=2]".into(),
        );
    }
    let out = Path::new(&a[2]);
    if out
        .canonicalize()
        .ok()
        .is_some_and(|p| p.starts_with(env!("CARGO_MANIFEST_DIR")))
        || out
            .parent()
            .and_then(|p| p.canonicalize().ok())
            .is_some_and(|p| p.starts_with(env!("CARGO_MANIFEST_DIR")))
    {
        return Err("speech results must stay outside the repository".into());
    }
    let seconds: f64 = a.get(4).and_then(|s| s.parse().ok()).unwrap_or(10.0);
    let cycles = a.get(5).and_then(|s| s.parse().ok()).unwrap_or(2);
    if cycles < 1 || !seconds.is_finite() || seconds < 0.0 {
        return Err("positive cycles and nonnegative finite seconds required".into());
    }
    let reader = hound::WavReader::open(&a[1]).map_err(|e| e.to_string())?;
    let source_seconds = reader.duration() as f64 / reader.spec().sample_rate as f64;
    drop(reader);
    if seconds > 0.0 && source_seconds > seconds + 0.01 {
        return Err("use an actual prefix WAV for a short memory gate; the decoder otherwise allocates the whole source before truncating".into());
    }
    let mut tuning = Tuning::for_export(Path::new(&a[0]));
    tuning.intra_threads = 4;
    match a[3].as_str() {
        "baseline" => (),
        "lowmem" => {
            tuning.no_prepack = true;
            tuning.device_initializers = true;
            tuning.no_mem_pattern = true;
            tuning.no_cpu_arena = true;
        }
        "prepacklowmem" => {
            tuning.no_prepack = false;
            tuning.device_initializers = true;
            tuning.no_mem_pattern = true;
            tuning.no_cpu_arena = true;
        }
        "noprepack" => tuning.no_prepack = true,
        "noarena" => {
            tuning.no_cpu_arena = true;
            tuning.no_mem_pattern = true;
        }
        other => return Err(format!("unknown preset {other}")),
    }
    transcrust_core::init_ort_default();
    let mut report = json!({"model":a[0], "wav":a[1], "preset":a[3], "seconds":seconds,
        "source_wav_seconds":source_seconds, "ort_build":ort::info(),"ort_version":ort_version(),
        "allocator":"mimalloc (same as desktop)", "threads":4,
        "chunk_mel_frames":tuning.chunk_frames, "before":memory()?, "cycles":[],"expected_cycles":cycles,"complete":false,
        "tuning":{"no_prepack":tuning.no_prepack,"device_initializers":tuning.device_initializers,
            "no_mem_pattern":tuning.no_mem_pattern,"no_cpu_arena":tuning.no_cpu_arena,"intra_threads":tuning.intra_threads}});
    for cycle in 0..cycles {
        let started = Instant::now();
        let mut model = Nemotron::load(Path::new(&a[0]), tuning)?;
        let mut row = json!({"cycle":cycle, "load_s":started.elapsed().as_secs_f64(), "loaded":memory()?, "runs":[]});
        eprintln!("loaded cycle {cycle}");
        for repeat in 0..2 {
            let started = Instant::now();
            let (text, chunks) = decode(&mut model, Path::new(&a[1]), seconds)?;
            row["runs"].as_array_mut().unwrap().push(json!({"repeat":repeat,
                "decode_s":started.elapsed().as_secs_f64(),"text":text,"chunks":chunks,"memory":memory()?}));
            eprintln!("decoded cycle {cycle} repeat {repeat}");
        }
        drop(model);
        row["dropped"] = memory()?;
        std::thread::sleep(Duration::from_millis(100));
        row["after_100ms"] = memory()?;
        // Diagnose both allocators separately: ORT's C allocations use glibc;
        // Rust vectors use the desktop's mimalloc. Neither trim is silently attributed to Drop.
        unsafe {
            libc::malloc_trim(0);
        }
        row["after_malloc_trim"] = memory()?;
        unsafe {
            mi_collect(true);
        }
        row["after_mimalloc_collect"] = memory()?;
        report["cycles"].as_array_mut().unwrap().push(row);
        fs::write(out, serde_json::to_vec_pretty(&report).unwrap()).map_err(|e| e.to_string())?;
        eprintln!("released cycle {cycle}");
    }
    report["complete"] = json!(true);
    fs::write(out, serde_json::to_vec_pretty(&report).unwrap()).map_err(|e| e.to_string())?;
    Ok(())
}

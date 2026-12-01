//! Native Rust Phonon process memory, system or the root app's mimalloc.
use std::{path::Path, sync::{Arc, atomic::{AtomicBool, AtomicUsize, Ordering}}, time::{Duration, Instant}};
use transcrust_phonon::{Phonon, Result};
#[cfg(feature = "use-mimalloc")]
#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

fn memory() -> (usize, usize, usize, usize) {
    let rollup = std::fs::read_to_string("/proc/self/smaps_rollup").unwrap_or_default();
    let status = std::fs::read_to_string("/proc/self/status").unwrap_or_default();
    let field = |text: &str, name: &str| text.lines().find_map(|line| line.strip_prefix(name)?.split_whitespace().next()?.parse::<usize>().ok()).unwrap_or(0);
    (field(&rollup, "Rss:"), field(&rollup, "Pss:"), field(&status, "VmHWM:"), field(&status, "VmSwap:"))
}
fn phase(name: &str, cycle: usize, seconds: f64) {
    let (rss, pss, hwm, swap) = memory();
    println!("{}", serde_json::json!({"phase":name,"cycle":cycle,"seconds":seconds,"rss_kib":rss,"pss_kib":pss,"hwm_kib":hwm,"swap_kib":swap}));
}
fn main() -> Result<()> {
    let args: Vec<_> = std::env::args().skip(1).collect();
    if args.len() < 2 { return Err("MODEL_DIR WAV [CYCLES=3]".into()); }
    let cycles: usize = args.get(2).map(|x| x.parse()).transpose()?.unwrap_or(3);
    let (audio, rate) = transcrust_core::audio::read_wav_mono(Path::new(&args[1]))?;
    let audio = transcrust_core::audio::resample_to_16k(&audio, rate);
    println!("{}", serde_json::json!({"allocator":if cfg!(feature="use-mimalloc"){"mimalloc (root app)"}else{"system"},"audio_seconds":audio.len() as f64 / 16000.}));
    phase("baseline", 0, 0.);
    let running = Arc::new(AtomicBool::new(true));
    let peak = Arc::new([AtomicUsize::new(0),AtomicUsize::new(0),AtomicUsize::new(0)]);
    let (run, peaks) = (running.clone(), peak.clone());
    let monitor = std::thread::spawn(move || while run.load(Ordering::Relaxed) {
        let (rss, pss, _, swap) = memory();
        for (slot, value) in peaks.iter().zip([rss, pss, rss+swap]) { slot.fetch_max(value, Ordering::Relaxed); }
        std::thread::sleep(Duration::from_millis(10));
    });
    for cycle in 1..=cycles {
        let start = Instant::now();
        let engine = Phonon::load(Path::new(&args[0]))?;
        phase("loaded", cycle, start.elapsed().as_secs_f64());
        for pass in 0..2 {
            let start = Instant::now();
            let result = engine.transcribe(&audio, None)?;
            phase(if pass==0{"first_decode"}else{"warm_decode"}, cycle, start.elapsed().as_secs_f64());
            println!("{}",serde_json::json!({"cycle":cycle,"pass":pass,"text":result.text,"tokens":result.tokens.iter().map(|x|[x.id,x.frame,x.duration]).collect::<Vec<_>>()}));
        }
        let start = Instant::now(); drop(engine);
        phase("closed", cycle, start.elapsed().as_secs_f64());
        std::thread::sleep(Duration::from_millis(500));
        phase("closed_500ms", cycle, start.elapsed().as_secs_f64());
    }
    running.store(false, Ordering::Relaxed); monitor.join().unwrap();
    println!("{}",serde_json::json!({"sampled_peak_rss_kib":peak[0].load(Ordering::Relaxed),"sampled_peak_pss_kib":peak[1].load(Ordering::Relaxed),"sampled_peak_rss_plus_swap_kib":peak[2].load(Ordering::Relaxed)}));
    Ok(())
}

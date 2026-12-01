//! ASR-only memory observation through the real desktop worker lifecycle.
use crate::{
    audio,
    model::{self, ModelKind},
    observe::Observer,
    transcription::TranscriptionService,
};
use serde::Serialize;
use serde_json::{json, Value};
use std::{
    fs,
    path::Path,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc, Mutex,
    },
    time::{Duration, Instant},
};

const LIMIT: u64 = 350_000_000;

#[derive(Clone, Copy, Default, Serialize)]
struct Memory {
    rss_bytes: u64,
    pss_bytes: u64,
    swap_bytes: u64,
    kernel_peak_rss_bytes: u64,
}

fn parse_memory(status: &str, smaps: &str) -> Result<Memory, String> {
    let field = |text: &str, name: &str| {
        text.lines()
            .find_map(|line| line.strip_prefix(name))
            .and_then(|s| s.split_whitespace().next()?.parse::<u64>().ok())
            .and_then(|n| n.checked_mul(1024))
            .ok_or_else(|| format!("missing or invalid process memory field {name}"))
    };
    let result = Memory {
        rss_bytes: field(smaps, "Rss:")?,
        pss_bytes: field(smaps, "Pss:")?,
        swap_bytes: field(status, "VmSwap:")?,
        kernel_peak_rss_bytes: field(status, "VmHWM:")?,
    };
    if result.rss_bytes == 0 || result.kernel_peak_rss_bytes == 0 {
        return Err("process RSS/HWM was zero; memory gate is unproven".into());
    }
    Ok(result)
}

fn memory() -> Result<Memory, String> {
    let status = fs::read_to_string("/proc/self/status").map_err(|e| e.to_string())?;
    let smaps = fs::read_to_string("/proc/self/smaps_rollup").map_err(|e| e.to_string())?;
    parse_memory(&status, &smaps)
}

#[derive(Clone, Copy, Default, Serialize)]
struct Peak {
    rss_bytes: u64,
    sampled_rss_plus_swap_bytes: u64,
    swap_bytes: u64,
}

impl Peak {
    fn observe(&mut self, m: Memory) {
        self.rss_bytes = self.rss_bytes.max(m.rss_bytes).max(m.kernel_peak_rss_bytes);
        self.swap_bytes = self.swap_bytes.max(m.swap_bytes);
        self.sampled_rss_plus_swap_bytes = self
            .sampled_rss_plus_swap_bytes
            .max(m.rss_bytes + m.swap_bytes);
    }
    fn conservative_bytes(&self) -> u64 {
        self.sampled_rss_plus_swap_bytes
            .max(self.rss_bytes + self.swap_bytes)
    }
}

fn save(path: &Path, report: &Value) -> Result<(), String> {
    fs::write(
        path,
        serde_json::to_vec_pretty(report).map_err(|e| e.to_string())?,
    )
    .map_err(|e| e.to_string())
}

pub async fn run(model_dir: &Path, wav: &Path, output: &Path, cycles: usize) -> Result<(), String> {
    let model_dir = model_dir.canonicalize().map_err(|e| e.to_string())?;
    let wav = wav.canonicalize().map_err(|e| e.to_string())?;
    let output = if output.is_absolute() {
        output.to_owned()
    } else {
        std::env::current_dir()
            .map_err(|e| e.to_string())?
            .join(output)
    };
    fs::create_dir_all(&output).map_err(|e| e.to_string())?;
    let output = output.canonicalize().map_err(|e| e.to_string())?;
    if output.starts_with(env!("CARGO_MANIFEST_DIR")) {
        return Err("ASR memory output must stay outside the repository".into());
    }
    if cycles == 0 {
        return Err("cycles must be positive".into());
    }
    let kind = model::model_kind(&model_dir).ok_or("unrecognized model directory")?;
    if !matches!(kind, ModelKind::Phonon | ModelKind::Nemotron) {
        return Err("ASR memory probe currently supports Phonon and Nemotron".into());
    }
    let report_path = output.join("asr-memory.json");
    let mut report = json!({
        "model": model_dir, "wav": wav, "pid": std::process::id(),
        "asr_only": true, "allocator": "root mimalloc", "limit_bytes": LIMIT,
        "exit_status_scope": "successful ASR and measurement; pass compares the approximate memory reference",
        "complete": false, "status": "preparing", "pass": null, "cycles": [],
        "scope": "real desktop worker including load/inference/shutdown; no decisions; worker reclaims unused allocator pages after dropping the model"
    });
    // An incomplete/error run must never leave an earlier PASS as its report.
    save(&report_path, &report)?;
    std::env::set_current_dir(&output).map_err(|e| e.to_string())?;
    let observer = Observer::new(0, false, false)?;
    let peak = Arc::new(Mutex::new(Peak::default()));
    let stop = Arc::new(AtomicBool::new(false));
    let sampler = {
        let peak = peak.clone();
        let stop = stop.clone();
        std::thread::spawn(move || -> Result<(), String> {
            while !stop.load(Ordering::Relaxed) {
                let snapshot = memory()?;
                peak.lock().map_err(|e| e.to_string())?.observe(snapshot);
                std::thread::sleep(Duration::from_millis(10));
            }
            Ok(())
        })
    };
    let result = async {
        let idle_seconds = std::env::var("TRANSCRUST_ASR_MEMORY_IDLE_SECS")
            .ok()
            .map(|s| s.parse::<u64>())
            .transpose()
            .map_err(|e| e.to_string())?
            .unwrap_or(60);
        let wait_ms = std::env::var("TRANSCRUST_ASR_MEMORY_WAIT_MS")
            .ok()
            .map(|s| s.parse::<u64>())
            .transpose()
            .map_err(|e| e.to_string())?
            .unwrap_or(0);
        report["idle_timeout_seconds"] = json!(idle_seconds);
        report["wait_between_takes_ms"] = json!(wait_ms);
        let (samples, rate) = audio::read_wav_mono(&wav)?;
        let samples = Arc::new(samples);
        report["baseline"] = json!(memory()?);
        report["status"] = json!("running");
        for cycle in 0..cycles {
            let service =
                TranscriptionService::new(model_dir.to_string_lossy().into(), kind, idle_seconds)?;
            let mut runs = Vec::new();
            let attempts = async {
                for repeat in 0..2 {
                    let (tx, rx) = mpsc::channel();
                    let input = samples.clone();
                    let feeder = std::thread::spawn(move || {
                        for piece in input.chunks((rate as usize * 30 / 1000).max(1)) {
                            if tx.send(piece.to_vec()).is_err() {
                                break;
                            }
                        }
                    });
                    let started = Instant::now();
                    let decoded = service.transcribe(observer.clone(), rx, rate).await;
                    let _ = feeder.join();
                    let text = decoded?;
                    let snapshot = memory()?;
                    println!(
                        "cycle {} {}: RSS {:.1} MB, swap {:.1} MB, {:.3}s",
                        cycle + 1,
                        if repeat == 0 {
                            "cold"
                        } else if wait_ms > 0 {
                            "after wait"
                        } else {
                            "warm"
                        },
                        snapshot.rss_bytes as f64 / 1e6,
                        snapshot.swap_bytes as f64 / 1e6,
                        started.elapsed().as_secs_f64()
                    );
                    runs.push(json!({"repeat": repeat, "text": text,
                        "elapsed_s": started.elapsed().as_secs_f64(), "memory": snapshot}));
                    if repeat == 0 && wait_ms > 0 {
                        tokio::time::sleep(Duration::from_millis(wait_ms)).await;
                        runs.last_mut().unwrap()["after_wait"] = json!(memory()?);
                    }
                }
                Ok::<(), String>(())
            }
            .await;
            // Close even when a decode or metric read failed.
            let started = Instant::now();
            let shutdown = service.shutdown();
            let shutdown_s = started.elapsed().as_secs_f64();
            drop(service);
            let closed = memory();
            tokio::time::sleep(Duration::from_millis(500)).await;
            let settled = memory();
            if let Ok(m) = settled {
                println!(
                    "cycle {} unloaded: RSS {:.1} MB, swap {:.1} MB, shutdown {:.3}s",
                    cycle + 1,
                    m.rss_bytes as f64 / 1e6,
                    m.swap_bytes as f64 / 1e6,
                    shutdown_s
                );
            }
            let error = attempts
                .err()
                .or_else(|| shutdown.err())
                .or_else(|| closed.as_ref().err().cloned())
                .or_else(|| settled.as_ref().err().cloned());
            report["cycles"].as_array_mut().unwrap().push(json!({
                "cycle": cycle, "runs": runs, "shutdown_s": shutdown_s,
                "closed": closed.ok(), "settled_500ms": settled.ok(), "error": error
            }));
            // Partial reports are explicitly incomplete and have no PASS verdict.
            save(&report_path, &report)?;
            if let Some(error) = error {
                return Err(error);
            }
        }
        Ok::<(), String>(())
    }
    .await;
    stop.store(true, Ordering::Relaxed);
    let monitored = sampler
        .join()
        .map_err(|_| "memory sampler panicked".to_string())
        .and_then(|result| result);
    let final_snapshot = memory();
    if let Ok(m) = final_snapshot {
        peak.lock().map_err(|e| e.to_string())?.observe(m);
    }
    let error = result
        .err()
        .or_else(|| monitored.err())
        .or_else(|| final_snapshot.err());
    let peak = *peak.lock().map_err(|e| e.to_string())?;
    let complete = error.is_none();
    let passed = peak.conservative_bytes() < LIMIT;
    report["complete"] = json!(complete);
    report["status"] = json!(if complete { "complete" } else { "error" });
    report["error"] = json!(error);
    report["peak"] = json!(peak);
    report["conservative_rss_plus_swap_bytes"] = json!(peak.conservative_bytes());
    report["pass"] = if complete { json!(passed) } else { Value::Null };
    // The authoritative verdict is written only after the sampler has joined.
    save(&report_path, &report)?;
    println!(
        "Peak RSS {:.1} MB; conservative RSS + swap {:.1} MB; {}",
        peak.rss_bytes as f64 / 1e6,
        peak.conservative_bytes() as f64 / 1e6,
        if !complete {
            "UNPROVEN"
        } else if passed {
            "BELOW 350 MB reference"
        } else {
            "ABOVE 350 MB reference"
        }
    );
    println!("Report: {}", report_path.display());
    if let Some(error) = error {
        return Err(error);
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unsampled_rss_peak_cannot_hide_behind_nonzero_swap() {
        let mut peak = Peak::default();
        peak.observe(Memory {
            rss_bytes: 200_000_000,
            kernel_peak_rss_bytes: 340_000_000,
            swap_bytes: 20_000_000,
            ..Memory::default()
        });
        assert_eq!(peak.conservative_bytes(), 360_000_000);
        assert!(peak.conservative_bytes() >= LIMIT);
    }

    #[test]
    fn missing_swap_is_not_reported_as_zero() {
        let smaps = "Rss: 100 kB\nPss: 90 kB\n";
        assert!(parse_memory("VmHWM: 110 kB\n", smaps).is_err());
        assert_eq!(
            parse_memory("VmHWM: 110 kB\nVmSwap: 0 kB\n", smaps)
                .unwrap()
                .swap_bytes,
            0
        );
    }
}

//! Desktop lifecycle adapter. Graph, weights and segmentation are native Rust.
use crate::observe::Observer;
use std::{
    path::Path,
    sync::{mpsc, Arc, Mutex},
    time::{Duration, Instant},
};
use tokio::sync::oneshot;
use transcrust_phonon::{segment::Segmenter, Phonon};

#[derive(Clone)]
pub struct PhononService {
    inner: Arc<Inner>,
}
struct Inner {
    dir: String,
    idle: u64,
    window_seconds: u32,
    tx: Mutex<Option<Worker>>,
}
struct Worker {
    tx: mpsc::Sender<Command>,
    thread: std::thread::JoinHandle<()>,
    ready: bool,
}
enum Command {
    Transcribe(Job),
    Shutdown,
}
struct Job {
    observer: Observer,
    rx: mpsc::Receiver<Vec<f32>>,
    rate: u32,
    window_seconds: u32,
    reply: oneshot::Sender<Result<String, String>>,
}
impl PhononService {
    /// Start consuming microphone audio now; delivery still waits for release.
    pub fn start_capture(
        &self,
        observer: Observer,
        audio: mpsc::Receiver<Vec<f32>>,
        rate: u32,
        bank: bool,
    ) -> (
        tokio::task::JoinHandle<Result<String, String>>,
        mpsc::Receiver<Vec<f32>>,
    ) {
        let (engine_audio, banked_audio) = tee_capture(audio, bank);
        let service = self.clone();
        let result =
            tokio::spawn(async move { service.transcribe(observer, engine_audio, rate).await });
        (result, banked_audio)
    }

    pub fn new(dir: String, idle: u64) -> Result<Self, String> {
        if !crate::model::has_phonon_model(Path::new(&dir)) {
            return Err(format!("missing native Phonon files in {dir}"));
        }
        let window_seconds = std::env::var("TRANSCRUST_PHONON_WINDOW_SECS")
            .map(|s| {
                s.parse::<u32>()
                    .map_err(|_| "invalid Phonon window seconds".to_string())
            })
            .unwrap_or(Ok(6))?;
        Segmenter::with_window_seconds(window_seconds)?;
        Ok(Self {
            inner: Arc::new(Inner {
                dir,
                idle,
                window_seconds,
                tx: Mutex::new(None),
            }),
        })
    }
    pub fn shutdown(&self) -> Result<(), String> {
        let mut slot = self.inner.tx.lock().map_err(|e| e.to_string())?;
        if let Some(worker) = slot.as_ref() {
            if !worker.ready && !worker.thread.is_finished() {
                let _ = worker.tx.send(Command::Shutdown);
                return Err(
                    "Phonon is still loading; stop requested, retry after it releases".into(),
                );
            }
        }
        if let Some(worker) = slot.take() {
            let _ = worker.tx.send(Command::Shutdown);
            drop(worker.tx);
            worker
                .thread
                .join()
                .map_err(|_| "Phonon worker failed during shutdown")?;
        }
        Ok(())
    }
    fn worker(
        &self,
        observer: &Observer,
    ) -> Result<std::sync::MutexGuard<'_, Option<Worker>>, String> {
        let mut slot = self.inner.tx.lock().map_err(|e| e.to_string())?;
        if let Some(worker) = &*slot {
            if !worker.thread.is_finished() {
                return if worker.ready {
                    Ok(slot)
                } else {
                    Err(
                        "previous Phonon load is still stopping; no second model was started"
                            .into(),
                    )
                };
            }
        }
        if let Some(worker) = slot.take() {
            let _ = worker.thread.join();
        }
        let (tx, rx) = mpsc::channel();
        let (ready, wait) = mpsc::channel();
        let inner = self.inner.clone();
        let observer = observer.clone();
        let thread = std::thread::Builder::new()
            .name("transcrust-phonon".into())
            .spawn(move || {
                let start = Instant::now();
                observer.phase("worker.start", "loading native Rust Phonon 2.5 English");
                let model = match Phonon::load(Path::new(&inner.dir)) {
                    Ok(m) => m,
                    Err(e) => {
                        let _ = ready.send(Err(e.to_string()));
                        return;
                    }
                };
                observer.phase(
                    "worker.start",
                    &format!(
                        "Phonon ready in {:.2}s; resident packed weights; {}-second window cap",
                        start.elapsed().as_secs_f64(),
                        inner.window_seconds
                    ),
                );
                let _ = ready.send(Ok(()));
                let mut last = Instant::now();
                loop {
                    let command = match rx.recv_timeout(Duration::from_secs(1)) {
                        Ok(command) => command,
                        Err(mpsc::RecvTimeoutError::Timeout) => {
                            if last.elapsed() <= Duration::from_secs(inner.idle) {
                                continue;
                            }
                            // Enqueue holds the same lock through send. Check
                            // once more under it before closing an idle worker.
                            // Never block on the lock: shutdown may hold it
                            // while waiting for this thread to finish.
                            let Ok(gate) = inner.tx.try_lock() else {
                                continue;
                            };
                            match rx.try_recv() {
                                Ok(command) => command,
                                Err(_) => {
                                    drop(rx);
                                    drop(gate);
                                    drop(model);
                                    crate::transcription::reclaim_unloaded_asr_memory();
                                    observer.phase("worker.idle", "Phonon model unloaded");
                                    break;
                                }
                            }
                        }
                        Err(mpsc::RecvTimeoutError::Disconnected) => {
                            drop(model);
                            crate::transcription::reclaim_unloaded_asr_memory();
                            observer.phase("worker.unload", "Phonon model dropped on switch");
                            break;
                        }
                    };
                    match command {
                        Command::Transcribe(job) => {
                            let result = transcribe_job(&model, &job);
                            let _ = job.reply.send(result);
                            last = Instant::now();
                        }
                        Command::Shutdown => {
                            drop(model);
                            crate::transcription::reclaim_unloaded_asr_memory();
                            observer.phase("worker.unload", "Phonon model dropped on switch");
                            break;
                        }
                    }
                }
            })
            .map_err(|e| e.to_string())?;
        *slot = Some(Worker {
            tx,
            thread,
            ready: false,
        });
        match wait.recv_timeout(Duration::from_secs(30)) {
            Ok(Ok(())) => {
                slot.as_mut().unwrap().ready = true;
                Ok(slot)
            }
            outcome => {
                let _ = slot.as_ref().unwrap().tx.send(Command::Shutdown);
                Err(match outcome {
                    Ok(Err(error)) => error,
                    Err(error) => {
                        format!("Phonon startup: {error}; worker remains tracked until release")
                    }
                    Ok(Ok(())) => unreachable!(),
                })
            }
        }
    }
    pub async fn transcribe(
        &self,
        observer: Observer,
        rx: mpsc::Receiver<Vec<f32>>,
        rate: u32,
    ) -> Result<String, String> {
        let mut audio = Some(rx);
        for _ in 0..2 {
            let (reply, wait) = oneshot::channel();
            let job = Job {
                observer: observer.clone(),
                rx: audio.take().unwrap(),
                rate,
                window_seconds: self.inner.window_seconds,
                reply,
            };
            let sent = {
                let worker = self.worker(&observer)?;
                worker.as_ref().unwrap().tx.send(Command::Transcribe(job))
            };
            match sent {
                Ok(()) => return wait.await.map_err(|e| e.to_string())?,
                Err(mpsc::SendError(Command::Transcribe(job))) => {
                    audio = Some(job.rx);
                    self.shutdown()?;
                }
                Err(mpsc::SendError(Command::Shutdown)) => unreachable!(),
            }
        }
        Err("Phonon worker exited before capture".into())
    }
}

/// Forward each original chunk immediately, retaining an exact copy only when
/// corpus recording is enabled. An engine failure must not discard the take.
pub(crate) fn tee_capture(
    audio: mpsc::Receiver<Vec<f32>>,
    bank: bool,
) -> (mpsc::Receiver<Vec<f32>>, mpsc::Receiver<Vec<f32>>) {
    let (engine_tx, engine_rx) = mpsc::channel();
    let (bank_tx, bank_rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut samples = Vec::new();
        for chunk in audio {
            if bank {
                samples.extend_from_slice(&chunk);
            }
            let _ = engine_tx.send(chunk);
        }
        drop(engine_tx);
        if bank {
            let _ = bank_tx.send(samples);
        }
    });
    (engine_rx, bank_rx)
}

fn transcribe_job(model: &Phonon, job: &Job) -> Result<String, String> {
    let mut resampler = crate::audio::StreamingResampler::new(job.rate, 16000);
    let mut segment = Segmenter::with_window_seconds(job.window_seconds)?;
    let mut frame = Vec::with_capacity(480);
    let mut parts = Vec::new();
    let mut work = Duration::ZERO;
    let mut push = |audio: &[f32]| -> Result<(), String> {
        for &sample in audio {
            frame.push(sample);
            if frame.len() == 480 {
                if let Some(piece) = segment.push(&frame) {
                    let start = Instant::now();
                    let result = model.transcribe(&piece, None).map_err(|e| e.to_string())?;
                    let elapsed = start.elapsed();
                    work += elapsed;
                    job.observer.phase(
                        "phonon.window",
                        &format!(
                            "{:.2}s audio; {:.2}s processing",
                            piece.len() as f64 / 16000.,
                            elapsed.as_secs_f64()
                        ),
                    );
                    if !result.text.is_empty() {
                        parts.push(result.text);
                    }
                }
                frame.clear();
            }
        }
        Ok(())
    };
    for chunk in job.rx.iter() {
        push(&resampler.push(&chunk))?;
    }
    let tail = Instant::now();
    push(&resampler.finish())?;
    drop(push);
    if !frame.is_empty() {
        if let Some(piece) = segment.push(&frame) {
            let result = model.transcribe(&piece, None).map_err(|e| e.to_string())?;
            if !result.text.is_empty() {
                parts.push(result.text);
            }
        }
    }
    let rest = segment.finish();
    let result = model.transcribe(&rest, None).map_err(|e| e.to_string())?;
    if !result.text.is_empty() {
        parts.push(result.text);
    }
    job.observer.phase(
        "phonon.stream",
        &format!(
            "{} text windows; {:.2}s completed-window work; {:.2}s drain/final tail",
            parts.len(),
            work.as_secs_f64(),
            tail.elapsed().as_secs_f64()
        ),
    );
    Ok(parts.join(" "))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn shutdown_releases_asr_before_return_even_with_a_spare_sender() {
        let owned_model = Arc::new(());
        let released = Arc::downgrade(&owned_model);
        let (tx, rx) = mpsc::channel();
        let spare_sender = tx.clone();
        let thread = std::thread::spawn(move || {
            assert!(matches!(
                rx.recv_timeout(Duration::from_secs(2)),
                Ok(Command::Shutdown)
            ));
            drop(owned_model);
        });
        let service = PhononService {
            inner: Arc::new(Inner {
                dir: String::new(),
                idle: 60,
                window_seconds: 6,
                tx: Mutex::new(Some(Worker {
                    tx,
                    thread,
                    ready: true,
                })),
            }),
        };
        service.shutdown().unwrap();
        assert!(released.upgrade().is_none(), "model outlived shutdown");
        assert!(spare_sender.send(Command::Shutdown).is_err());
        service.shutdown().unwrap();
    }

    #[test]
    fn timed_out_load_stays_tracked_until_the_worker_exits() {
        let (tx, rx) = mpsc::channel();
        let (release, loading) = mpsc::channel();
        let thread = std::thread::spawn(move || {
            loading.recv_timeout(Duration::from_secs(2)).unwrap();
            assert!(matches!(rx.recv().unwrap(), Command::Shutdown));
        });
        let service = PhononService {
            inner: Arc::new(Inner {
                dir: String::new(),
                idle: 60,
                window_seconds: 6,
                tx: Mutex::new(Some(Worker {
                    tx,
                    thread,
                    ready: false,
                })),
            }),
        };
        assert!(service.shutdown().is_err());
        assert!(service.inner.tx.lock().unwrap().is_some());
        release.send(()).unwrap();
        let deadline = Instant::now() + Duration::from_secs(2);
        while !service
            .inner
            .tx
            .lock()
            .unwrap()
            .as_ref()
            .unwrap()
            .thread
            .is_finished()
        {
            assert!(Instant::now() < deadline);
            std::thread::yield_now();
        }
        service.shutdown().unwrap();
        assert!(service.inner.tx.lock().unwrap().is_none());
    }

    #[tokio::test(flavor = "multi_thread")]
    #[ignore = "local model and banked take; replays at microphone pace without injection"]
    async fn paced_capture_preserves_transcript_and_audio() {
        let wav = std::env::var("TRANSCRUST_PHONON_REPLAY").expect("set replay WAV path");
        let model = std::env::var("TRANSCRUST_PHONON_MODEL").expect("set native model directory");
        let (samples, rate) = crate::audio::read_wav_mono(Path::new(&wav)).unwrap();
        let expected: serde_json::Value =
            serde_json::from_slice(&std::fs::read(Path::new(&wav).with_extension("json")).unwrap())
                .unwrap();
        // Separate probe log: never truncate the running daemon's latest.log.
        let observer = Observer::dec_probe().unwrap();
        let service = PhononService::new(model, 60).unwrap();
        let (tx, rx) = mpsc::channel();
        let (pending, bank) = service.start_capture(observer.clone(), rx, rate, true);
        let original = samples.clone();
        let feed = tokio::task::spawn_blocking(move || {
            let start = Instant::now();
            let mut sent = 0usize;
            for chunk in samples.chunks(rate as usize * 30 / 1000) {
                let deadline = start + Duration::from_secs_f64(sent as f64 / rate as f64);
                std::thread::sleep(deadline.saturating_duration_since(Instant::now()));
                tx.send(chunk.to_vec()).unwrap();
                sent += chunk.len();
            }
            std::thread::sleep(
                (start + Duration::from_secs_f64(sent as f64 / rate as f64))
                    .saturating_duration_since(Instant::now()),
            );
            observer.phase("test.release", "microphone sender closing");
            let released = Instant::now();
            drop(tx);
            released
        });
        let released = feed.await.unwrap();
        let text = pending.await.unwrap().unwrap();
        let tail = released.elapsed().as_secs_f64();
        assert_eq!(text, expected["raw"].as_str().unwrap());
        assert_eq!(bank.recv().unwrap(), original);
        eprintln!(
            "paced Phonon replay: exact transcript and corpus audio; {tail:.3}s after release"
        );
    }

    #[test]
    fn capture_reaches_engine_before_stop_and_banks_exact_samples() {
        let (tx, rx) = mpsc::channel();
        let (engine, bank) = tee_capture(rx, true);
        tx.send(vec![0.125, -0.25]).unwrap();
        // The capture sender is still open: inference cannot wait for release.
        assert_eq!(
            engine.recv_timeout(Duration::from_secs(1)).unwrap(),
            vec![0.125, -0.25]
        );
        assert!(matches!(bank.try_recv(), Err(mpsc::TryRecvError::Empty)));
        tx.send(vec![0.5]).unwrap();
        drop(tx);
        assert_eq!(engine.into_iter().flatten().collect::<Vec<_>>(), vec![0.5]);
        assert_eq!(
            bank.recv_timeout(Duration::from_secs(1)).unwrap(),
            vec![0.125, -0.25, 0.5]
        );
    }
    #[test]
    fn engine_failure_preserves_audio_and_disabled_banking_keeps_no_copy() {
        let (tx, rx) = mpsc::channel();
        let (engine, bank) = tee_capture(rx, true);
        drop(engine);
        tx.send(vec![0.25]).unwrap();
        drop(tx);
        assert_eq!(
            bank.recv_timeout(Duration::from_secs(1)).unwrap(),
            vec![0.25]
        );
        let (tx, rx) = mpsc::channel();
        let (engine, bank) = tee_capture(rx, false);
        tx.send(vec![0.5]).unwrap();
        drop(tx);
        assert_eq!(engine.into_iter().flatten().collect::<Vec<_>>(), vec![0.5]);
        assert!(bank.recv_timeout(Duration::from_secs(1)).is_err());
    }
}

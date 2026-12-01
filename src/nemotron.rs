//! Desktop worker adapter over the shared Nemotron driver.
use crate::observe::Observer;
use std::sync::{mpsc, Arc, Mutex};
use std::time::{Duration, Instant};
use tokio::sync::oneshot;
pub use transcrust_core::nemotron::*;

const WORKER_IDLE_CHECK_INTERVAL: Duration = Duration::from_secs(1);
const WORKER_STARTUP_TIMEOUT: Duration = Duration::from_secs(20);

pub struct NemotronService {
    inner: Arc<ServiceInner>,
}

struct ServiceInner {
    model_dir: String,
    tx: Mutex<Option<Worker>>,
    idle_timeout_secs: u64,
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
    audio_rx: mpsc::Receiver<Vec<f32>>,
    source_sample_rate: u32,
    reply_tx: oneshot::Sender<Result<String, String>>,
}

impl Clone for NemotronService {
    fn clone(&self) -> Self {
        Self {
            inner: Arc::clone(&self.inner),
        }
    }
}

impl NemotronService {
    pub fn new(model_dir: impl Into<String>, idle_timeout_secs: u64) -> Result<Self, String> {
        let model_dir = model_dir.into();
        // Fail at construction with a named directory rather than 20 s later on
        // the worker-startup timeout, same as the other two services.
        if !crate::model::has_nemotron_model(std::path::Path::new(&model_dir)) {
            return Err(format!("incomplete Nemotron model directory: {model_dir}"));
        }
        Ok(Self {
            inner: Arc::new(ServiceInner {
                model_dir,
                tx: Mutex::new(None),
                idle_timeout_secs,
            }),
        })
    }

    /// Release the model now instead of waiting out `idle_timeout_secs`.
    pub fn shutdown(&self) -> Result<(), String> {
        let mut slot = self.inner.tx.lock().map_err(|e| e.to_string())?;
        if let Some(worker) = slot.as_ref() {
            if !worker.ready && !worker.thread.is_finished() {
                let _ = worker.tx.send(Command::Shutdown);
                return Err(
                    "Nemotron is still loading; stop requested, retry after it releases".into(),
                );
            }
        }
        if let Some(worker) = slot.take() {
            let _ = worker.tx.send(Command::Shutdown);
            drop(worker.tx);
            worker
                .thread
                .join()
                .map_err(|_| "Nemotron worker failed during shutdown")?;
        }
        Ok(())
    }

    pub async fn transcribe(
        &self,
        observer: Observer,
        audio_rx: mpsc::Receiver<Vec<f32>>,
        source_sample_rate: u32,
    ) -> Result<String, String> {
        let mut audio_rx = Some(audio_rx);
        for attempt in 0..2 {
            let (reply_tx, reply_rx) = oneshot::channel();
            let rx = audio_rx.take().expect("audio_rx should be available");
            let job = Job {
                observer: observer.clone(),
                audio_rx: rx,
                source_sample_rate,
                reply_tx,
            };
            let sent = {
                let worker = self.ensure_worker(&observer)?;
                worker.as_ref().unwrap().tx.send(Command::Transcribe(job))
            };
            match sent {
                Ok(()) => {
                    return reply_rx
                        .await
                        .map_err(|e| format!("nemotron worker reply failed: {e}"))?
                }
                Err(mpsc::SendError(Command::Transcribe(job))) => {
                    // Worker exited on its idle timeout: recover the receiver
                    // and retry against a fresh one.
                    audio_rx = Some(job.audio_rx);
                    self.shutdown()?;
                    if attempt == 0 {
                        observer.phase("worker.retry", "worker unloaded, respawning");
                    }
                }
                Err(mpsc::SendError(Command::Shutdown)) => unreachable!(),
            }
        }
        Err("failed to send transcription job after retries".into())
    }

    fn ensure_worker(
        &self,
        observer: &Observer,
    ) -> Result<std::sync::MutexGuard<'_, Option<Worker>>, String> {
        let mut guard = self
            .inner
            .tx
            .lock()
            .map_err(|_| "nemotron worker state lock poisoned".to_string())?;
        if let Some(worker) = guard.as_ref() {
            if !worker.thread.is_finished() {
                return if worker.ready {
                    Ok(guard)
                } else {
                    Err(
                        "previous Nemotron load is still stopping; no second model was started"
                            .into(),
                    )
                };
            }
        }
        if let Some(worker) = guard.take() {
            let _ = worker.thread.join();
        }

        observer.phase(
            "worker.start",
            "starting Nemotron worker on first transcription",
        );
        let (tx, rx) = mpsc::channel::<Command>();
        let (ready_tx, ready_rx) = mpsc::channel::<Result<(), String>>();
        let inner = Arc::clone(&self.inner);
        let startup_observer = observer.clone();

        let thread = std::thread::Builder::new()
            .name("transcrust-nemotron".into())
            .spawn(move || worker_main(startup_observer, inner, rx, ready_tx))
            .map_err(|e| format!("failed to spawn nemotron worker: {e}"))?;

        *guard = Some(Worker {
            tx,
            thread,
            ready: false,
        });
        match ready_rx.recv_timeout(WORKER_STARTUP_TIMEOUT) {
            Ok(Ok(())) => {
                guard.as_mut().unwrap().ready = true;
                Ok(guard)
            }
            outcome => {
                let _ = guard.as_ref().unwrap().tx.send(Command::Shutdown);
                Err(match outcome {
                    Ok(Err(error)) => error,
                    Err(_) => "timed out waiting for Nemotron startup; worker remains tracked until release".into(),
                    Ok(Ok(())) => unreachable!(),
                })
            }
        }
    }
}

fn worker_main(
    observer: Observer,
    inner: Arc<ServiceInner>,
    rx: mpsc::Receiver<Command>,
    ready_tx: mpsc::Sender<Result<(), String>>,
) {
    let idle_timeout = Duration::from_secs(inner.idle_timeout_secs);
    observer.phase("worker.start", "loading Nemotron model on demand");

    let model_dir = std::path::Path::new(&inner.model_dir);
    let mut model = match Nemotron::load(model_dir, Tuning::for_export(model_dir)) {
        Ok(model) => {
            observer.phase(
                "worker.start",
                &format!(
                    "Nemotron model loaded, {} ms chunks",
                    model.chunk_frames() * 10
                ),
            );
            observer.notify(
                "Transcrust ready",
                "Nemotron model loaded and worker is ready.",
            );
            let _ = ready_tx.send(Ok(()));
            model
        }
        Err(e) => {
            observer.error("worker.start", &e);
            let _ = ready_tx.send(Err(e));
            return;
        }
    };

    let mut last_activity = Instant::now();

    loop {
        let command = match rx.recv_timeout(WORKER_IDLE_CHECK_INTERVAL) {
            Ok(command) => command,
            Err(mpsc::RecvTimeoutError::Timeout) => {
                if last_activity.elapsed() <= idle_timeout {
                    continue;
                }
                // Enqueue keeps this lock through send. Recheck queued work
                // under the same lock before closing an idle receiver.
                // try_lock avoids blocking a controller that is joining us.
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
                        observer.phase(
                            "worker.idle",
                            &format!(
                                "model unloaded after {}s inactivity",
                                inner.idle_timeout_secs
                            ),
                        );
                        break;
                    }
                }
            }
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                drop(model);
                crate::transcription::reclaim_unloaded_asr_memory();
                observer.phase("worker.unload", "model dropped on switch");
                observer.notify("Transcrust", "Previous engine unloaded");
                return;
            }
        };
        match command {
            Command::Transcribe(job) => {
                let result = transcribe_job(
                    &job.observer,
                    &mut model,
                    job.audio_rx,
                    job.source_sample_rate,
                );
                last_activity = Instant::now();
                let _ = job.reply_tx.send(result);
            }
            Command::Shutdown => {
                drop(model);
                crate::transcription::reclaim_unloaded_asr_memory();
                observer.phase("worker.unload", "model dropped on switch");
                return;
            }
        }
    }

    observer.phase("worker.stop", "worker channel closed");
}

fn transcribe_job(
    observer: &Observer,
    model: &mut Nemotron,
    audio_rx: mpsc::Receiver<Vec<f32>>,
    source_sample_rate: u32,
) -> Result<String, String> {
    // Encode while the user is still talking.
    //
    // The batch engines drain the capture and then work; a cache-aware
    // streaming encoder is built to do the work *during* the capture, so the
    // wait after the toggle is one chunk plus a tail decode rather than the
    // whole capture's compute. Both the resampler and the frontend carry state
    // across chunk boundaries, and both are pinned by tests against their batch
    // equivalents — without that this path would quietly disagree with `--wav`.
    observer.phase("transcription.stream", "encoding while recording");
    let mut resampler = crate::audio::StreamingResampler::new(source_sample_rate, 16_000);
    let mut frontend = model.streaming_frontend()?;
    let mut state = model.stream_begin();
    let started = Instant::now();
    let mut samples_in = 0usize;
    let mut chunk_count = 0usize;
    let mut busy = std::time::Duration::ZERO;

    while let Ok(chunk) = audio_rx.recv() {
        chunk_count += 1;
        samples_in += chunk.len();
        let work = Instant::now();
        let audio_16k = resampler.push(&chunk);
        if let Some(mel) = frontend.push(&audio_16k)? {
            model.stream_push(&mut state, &mel)?;
        }
        busy += work.elapsed();
    }

    if samples_in < (source_sample_rate as usize / 10) {
        return Ok(String::new());
    }

    // The tail: whatever the filters were still holding, then the last partial
    // chunk. This is the only part the user actually waits for.
    let tail = Instant::now();
    let audio_16k = resampler.finish();
    if let Some(mel) = frontend.push(&audio_16k)? {
        model.stream_push(&mut state, &mel)?;
    }
    if let Some(mel) = frontend.finish()? {
        model.stream_push(&mut state, &mel)?;
    }
    let (text, chunks) = model.stream_finish(&mut state)?;
    let tail = tail.elapsed();

    observer.phase(
        "transcription.stream",
        &format!(
            "{chunk_count} audio chunks, {chunks} encoder chunks, {:.2}s encoding hidden under {:.2}s of speech, {:.2}s tail",
            busy.as_secs_f64(),
            started.elapsed().as_secs_f64() - tail.as_secs_f64(),
            tail.as_secs_f64()
        ),
    );
    Ok(text.trim().to_string())
}

#[cfg(test)]
mod lifecycle_tests {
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
        let service = NemotronService {
            inner: Arc::new(ServiceInner {
                model_dir: String::new(),
                tx: Mutex::new(Some(Worker {
                    tx,
                    thread,
                    ready: true,
                })),
                idle_timeout_secs: 60,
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
        let service = NemotronService {
            inner: Arc::new(ServiceInner {
                model_dir: String::new(),
                idle_timeout_secs: 60,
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
}

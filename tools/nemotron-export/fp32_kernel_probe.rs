//! Small native probe linked against the desktop's already-built ORT crate.
//! MODEL.onnx OUT.json PREPACK(0|1); synthetic input, no speech/model mutation.
use std::{fs, path::Path, time::Instant};
use ort::{session::Session,value::{Tensor,ValueType}};
use serde_json::json;

#[global_allocator]
static GLOBAL: mimalloc::MiMalloc = mimalloc::MiMalloc;

fn main() -> Result<(),String> {
    let args:Vec<_> = std::env::args().skip(1).collect();
    if args.len()!=3 || !["0","1"].contains(&args[2].as_str()) {
        return Err("MODEL.onnx OUT.json PREPACK(0|1)".into());
    }
    let output = Path::new(&args[1]);
    if !output.is_absolute() || output.starts_with("/home/john/repos/transcrust") {
        return Err("probe output must be absolute and outside repository".into());
    }
    let _ = ort::init().with_telemetry(false).commit();
    let prepack = args[2]=="1";
    let started = Instant::now();
    let mut session = Session::builder().map_err(|e|e.to_string())?
        .with_intra_threads(4).map_err(|e|e.to_string())?
        .with_prepacking(prepack).map_err(|e|e.to_string())?
        .with_memory_pattern(false).map_err(|e|e.to_string())?
        .with_execution_providers([ort::ep::CPU::default().with_arena_allocator(false).build()]).map_err(|e|e.to_string())?
        .commit_from_file(&args[0]).map_err(|e|e.to_string())?;
    let loaded_s = started.elapsed().as_secs_f64();
    let dims:Vec<usize> = match session.inputs()[0].dtype() {
        ValueType::Tensor{shape,..} => shape.iter().map(|v|usize::try_from(*v).ok().filter(|n|*n>0).ok_or("expected positive fixed input dimensions".to_string())).collect::<Result<_,_>>()?,
        _ => return Err("expected tensor input".into())
    };
    let values:Vec<f32> = (0..dims.iter().product::<usize>()).map(|i|((i as f32)*0.037).sin()).collect();
    let input = Tensor::from_array((dims.clone(),values)).map_err(|e|e.to_string())?;
    let started = Instant::now();
    let outputs = session.run(ort::inputs!["a"=>input]).map_err(|e|e.to_string())?;
    let run_s = started.elapsed().as_secs_f64();
    let read = |name:&str| -> Result<Vec<f32>,String> { outputs[name].try_extract_tensor::<f32>().map(|(_,v)|v.to_vec()).map_err(|e|e.to_string()) };
    let dynamic = read("dynamic")?;
    let compare = |reference:&[f32]| {
        let (mut e,mut norm,mut maximum) = (0f64,0f64,0f64);
        for (x,y) in dynamic.iter().zip(reference) { let d=*x as f64-*y as f64; e+=d*d; norm+=(*y as f64).powi(2); maximum=maximum.max(d.abs()); }
        json!({"relative_rms":(e/norm.max(1e-30)).sqrt(),"max_abs":maximum,
            "bit_identical":dynamic.iter().zip(reference).all(|(x,y)|x.to_bits()==y.to_bits())})
    };
    let version = unsafe{std::ffi::CStr::from_ptr(((*ort::sys::OrtGetApiBase()).GetVersionString)()).to_string_lossy().into_owned()};
    let report = json!({"ort_build":ort::info(),"ort_version":version,"model":args[0],
        "prepacking":prepack,"shape":dims,"load_s":loaded_s,"run_s_including_references":run_s,
        "dynamic_vs_static_q4":compare(&read("static")?),
        "dynamic_vs_dequantized_reference":compare(&read("reference")?),
        "process_status":fs::read_to_string("/proc/self/status").map_err(|e|e.to_string())?.lines()
            .filter(|s|s.starts_with("VmRSS:")||s.starts_with("VmHWM:")||s.starts_with("VmSwap:" )).collect::<Vec<_>>(),
        "complete":true,"scope":"native synthetic kernel only; not ASR memory acceptance"});
    fs::write(output,serde_json::to_vec_pretty(&report).map_err(|e|e.to_string())?).map_err(|e|e.to_string())?;
    println!("{}",report);
    Ok(())
}

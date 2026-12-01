import json,time,resource,sys
from pathlib import Path
import numpy as np,soundfile as sf
import soxr
import sherpa_onnx
root=Path('/tmp/transcrust-model-review-2026-11-29/bark')
out=Path(sys.argv[1]);model=root
wave,rate=sf.read('/home/john/repos/transcrust/tools/bench-clips/chat-03s.wav',dtype='float32',always_2d=True);wave=wave.mean(1)
wave16=soxr.resample(wave,rate,16000).astype('float32')
cases=[('original48k',wave,rate),('resample16k',wave16,16000),('pad300ms16k',np.pad(wave16,(4800,4800)),16000)]
start=time.perf_counter()
rec=sherpa_onnx.OfflineRecognizer.from_transducer(encoder=str(model/'encoder.int8.onnx'),decoder=str(model/'decoder.int8.onnx'),joiner=str(model/'joiner.int8.onnx'),tokens=str(model/'tokens.txt'),model_type='nemo_transducer',num_threads=4)
report={'sherpa_version':sherpa_onnx.__version__,'load_s':time.perf_counter()-start,'cases':[]}
for label,audio,sr in cases:
 s=rec.create_stream();s.accept_waveform(sr,audio);start=time.perf_counter();rec.decode_stream(s);text=s.result.text.replace('<unk>','').strip()
 report['cases'].append({'case':label,'rate':sr,'samples':len(audio),'text':text,'decode_s':time.perf_counter()-start})
 report['peak_rss_kib']=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
 out.write_text(json.dumps(report,indent=2)+'\n');print(label,repr(text),flush=True)

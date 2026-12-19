"""WeSpeaker ECAPA-TDNN512-LM, official pinned ONNX, CC BY 4.0.
Kaldi-compatible 80-bin Hamming fbank + per-utterance CMN, no dither at inference.
No torch and no execution of supplied model code. Raw input is memory-only.
"""
from pathlib import Path
from functools import lru_cache
import numpy as np
import kaldi_native_fbank as knf
import onnxruntime as ort

MODEL=Path(__file__).parent/'models/ecapa/voxceleb_ECAPA512_LM.onnx'
@lru_cache(maxsize=1)
def load_speaker():
    opts=ort.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1
    return ort.InferenceSession(str(MODEL),opts,providers=['CPUExecutionProvider'])

def features(pcm):
    opts=knf.FbankOptions()
    opts.frame_opts.dither=0;opts.frame_opts.snip_edges=True
    opts.frame_opts.samp_freq=16000;opts.frame_opts.frame_length_ms=25;opts.frame_opts.frame_shift_ms=10
    opts.frame_opts.window_type='hamming';opts.mel_opts.num_bins=80
    bank=knf.OnlineFbank(opts)
    bank.accept_waveform(16000,(np.asarray(pcm,np.float32)*32768).tolist())
    bank.input_finished()
    f=np.stack([bank.get_frame(i) for i in range(bank.num_frames_ready)])
    return (f-f.mean(axis=0,keepdims=True))[None].astype(np.float32)

def embed(pcm):
    if len(pcm)<6400:raise ValueError('More speech required')
    model=load_speaker()
    out=model.run(None,{model.get_inputs()[0].name:features(pcm)})[0].ravel()
    return out/(np.linalg.norm(out)+1e-12)

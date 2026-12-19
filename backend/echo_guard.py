"""Playback-reference echo detector; WebRTC is the only AEC processor.
Only strongly matched replay is gated. Uncorrelated double-talk is preserved.
Audio windows stay in bounded RAM and are wiped at session close.
"""
from collections import deque
import threading,time
import numpy as np
from scipy.signal import correlate,butter,sosfilt

class EchoGuard:
    def __init__(self):
        self.reference=deque();self.reference_samples=0;self.mic=np.zeros(0,np.float32)
        self.lock=threading.Lock();self.last_reference=0.;self.echo_until=0.
        self.correlation=None;self.filtered_frames=0;self.previous_mic=0.;self.previous_ref=0.
        self.echo_active=False
        self.sos=butter(3,[120,1200],btype='bandpass',fs=8000,output='sos')
        self.ref_state=np.zeros((len(self.sos),2));self.mic_state=np.zeros((len(self.sos),2))
    def reference_frame(self,pcm):
        x=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
        count=len(x)//2
        if not count:return
        x=x[:count*2].reshape(-1,2).mean(axis=1)
        with self.lock:
            y,self.ref_state=sosfilt(self.sos,x,zi=self.ref_state)
            y=y.astype(np.float32)
            self.reference.append(y);self.reference_samples+=len(y);self.last_reference=time.monotonic()
            while self.reference_samples>20000 and self.reference:
                extra=self.reference_samples-20000
                oldest=self.reference.popleft()
                drop=min(extra,len(oldest));self.reference_samples-=drop
                if drop<len(oldest):self.reference.appendleft(oldest[drop:])
    def process(self,pcm):
        x=np.frombuffer(pcm,dtype='<i2').astype(np.float32)/32768
        count=len(x)//2
        if not count:return False
        x=x[:count*2].reshape(-1,2).mean(axis=1)
        y,self.mic_state=sosfilt(self.sos,x,zi=self.mic_state)
        self.mic=np.concatenate((self.mic,y.astype(np.float32)))[-768:]
        if len(self.mic)<512:return False
        with self.lock:
            if time.monotonic()-self.last_reference>2 or self.reference_samples<len(self.mic):
                self.correlation=None;self.echo_active=False;return False
            refs=tuple(self.reference)
        ref=np.concatenate(refs);mic=self.mic
        energy=float(np.dot(mic,mic))
        if energy<1e-8:self.correlation=0.;return False
        sums=np.concatenate(([0.],np.cumsum(ref.astype(float)**2)))
        window_energy=sums[len(mic):]-sums[:-len(mic)]
        dots=correlate(ref,mic,mode='valid',method='fft')
        scores=np.abs(dots)/np.sqrt(np.maximum(window_energy*energy,1e-16))
        self.correlation=float(np.clip(np.max(scores),0,1))
        # Codec/reverberation can lower coherence during a syllable. Once replay
        # is confirmed, use hysteresis rather than repeatedly reopening its VAD.
        matched=self.correlation>=(.72 if self.echo_active else .93)
        self.echo_active=matched
        if matched:self.filtered_frames+=1;self.echo_until=time.monotonic()+.15
        return matched
    def close(self):
        with self.lock:
            for frame in self.reference:frame.fill(0)
            self.reference.clear();self.reference_samples=0
        self.mic.fill(0);self.mic=np.zeros(0,np.float32)

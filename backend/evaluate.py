from __future__ import annotations
import argparse
import asyncio
from contextlib import aclosing
import csv
import json
import math
import re
import time
import unicodedata
from pathlib import Path
import numpy as np
import soundfile as sf
from dotenv import load_dotenv
from protocol import keyterms

def rms(samples):
    return float(np.sqrt(np.mean(np.square(np.asarray(samples,dtype=np.float64)))))

def mix_noise(signal, noise, snr_db=10.0, seed=20261218):
    signal=np.asarray(signal,dtype=np.float64)
    noise=np.asarray(noise,dtype=np.float64)
    if signal.ndim!=1 or noise.ndim!=1 or len(signal)==0 or len(noise)==0:
        raise ValueError('Nonempty mono signal and noise required.')
    rng=np.random.default_rng(seed)
    start=int(rng.integers(0,len(noise)))
    tiled=np.tile(noise,math.ceil((start+len(signal))/len(noise)))[start:start+len(signal)]
    sr,nr=rms(signal),rms(tiled)
    if sr==0 or nr==0:
        raise ValueError('Cannot set SNR for silent signal or noise.')
    scaled=tiled*(sr/(nr*10**(snr_db/20)))
    mixed=signal+scaled
    peak=max(1.0,float(np.max(np.abs(mixed)))*1.001)
    mixed/=peak
    return mixed.astype(np.float32),{'signal_rms':sr/peak,'noise_rms':rms(scaled)/peak,'snr_db_measured':20*math.log10(sr/rms(scaled)),'normalization':peak}

def normalized(text):
    value=unicodedata.normalize('NFKC',text).casefold()
    return re.sub(r'[^\w]+',' ',value,flags=re.UNICODE).strip()

def recalled(text, terms):
    haystack=' '+normalized(text)+' '
    return [term for term in terms if ' '+normalized(term)+' ' in haystack]

def validate_manifest(path: Path):
    try:
        data=json.loads(path.read_text(encoding='utf8'))
    except (OSError,ValueError):
        raise ValueError('Evaluation manifest is missing or invalid.') from None
    if not data.get('recording_consent') or not data.get('license') or not data.get('noise_audio'):
        raise ValueError('NOT RUN: consented recordings, their license and a classroom noise file have not been supplied.')
    if len(data.get('utterances',[]))!=20 or len(set(data.get('terms',[])))!=25:
        raise ValueError('The official suite requires 20 utterances and 25 distinct target terms.')
    all_terms=set()
    for u in data['utterances']:
        if not u.get('audio') or not (path.parent/u['audio']).is_file():
            raise ValueError(f"Missing consented audio for {u.get('id','utterance')}.")
        if u.get('language') not in {'mr-IN','hi-IN','en-IN'}:
            raise ValueError('Unsupported corpus language.')
        all_terms.update(u.get('terms',[]))
    if all_terms!=set(data['terms']):
        raise ValueError('Expected term coverage does not match the 25-term vocabulary.')
    if not (path.parent/data['noise_audio']).is_file():
        raise ValueError('Classroom noise recording is missing.')
    return data

def load_audio(path):
    audio,sample_rate=sf.read(path,dtype='float32')
    if sample_rate!=16000 or audio.ndim!=1:
        raise ValueError(f'{Path(path).name}: use mono 16 kHz audio; no implicit resampling in the benchmark.')
    return audio

async def recognize_audio(audio,language,terms):
    from livekit import rtc
    from livekit.agents import stt
    from livekit.plugins import sarvam
    recognizer=sarvam.STTRealtime(model='saaras:v4',language=language,mode='codemix',stream_type='fast',keyterms=terms or None,vad_sot_threshold=.6,vad_min_silence_ms=400,vad_min_speech_ms=180,sample_rate=16000)
    final=[]
    end=None
    finalization=None
    speech_starts=0
    started=time.monotonic()
    # One socket receives continuous 20 ms frames; trailing silence gives genuine endpointing.
    try:
        async with recognizer.stream() as stream:
            async def send():
                frames=np.concatenate([audio,np.zeros(16000,dtype=np.float32)])
                origin=time.monotonic()
                for offset in range(0,len(frames),320):
                    pcm=(np.clip(frames[offset:offset+320],-1,1)*32767).astype('<i2').tobytes()
                    stream.push_frame(rtc.AudioFrame(pcm,16000,1,len(pcm)//2))
                    await asyncio.sleep(max(0,origin+(offset+320)/16000-time.monotonic()))
                stream.end_input()
            async def receive():
                nonlocal end,finalization,speech_starts
                async for event in stream:
                    if event.type==stt.SpeechEventType.START_OF_SPEECH:
                        speech_starts+=1
                    if event.type==stt.SpeechEventType.END_OF_SPEECH:
                        end=time.monotonic()
                    if event.type==stt.SpeechEventType.FINAL_TRANSCRIPT and event.alternatives:
                        final.append(event.alternatives[0].text)
                        if end is not None:
                            finalization=(time.monotonic()-end)*1000
            async with asyncio.timeout(len(audio)/16000+20):
                await asyncio.gather(send(),receive())
        return {'transcript':' '.join(final),'status':'ok' if final else 'no_final','speech_starts':speech_starts,'stt_finalization_ms':finalization,'elapsed_ms':(time.monotonic()-started)*1000}
    except Exception as exc:
        return {'transcript':' '.join(final),'status':'timeout' if isinstance(exc,TimeoutError) else 'provider_error','speech_starts':speech_starts,'stt_finalization_ms':None,'elapsed_ms':(time.monotonic()-started)*1000}
    finally:
        await recognizer.aclose()

async def run_evaluation(path: Path, progress=lambda p:None):
    corpus=validate_manifest(path)
    noise=load_audio(path.parent/corpus['noise_audio'])
    rows=[]
    for index,u in enumerate(corpus['utterances']):
        clean=load_audio(path.parent/u['audio'])
        noisy,mix=mix_noise(clean,noise,10.0,corpus.get('seed',20261218)+index)
        for environment,audio in [('clean',clean),('noisy_10db',noisy)]:
            for condition in (['baseline','keyterms'] if index%2==0 else ['keyterms','baseline']):
                # Exact same vocabulary in each hinted condition; deduplicate before provider validation.
                terms=list(dict.fromkeys(keyterms(u['subject'])+u['terms']))[:50] if condition=='keyterms' else []
                result=await recognize_audio(audio,u['language'],terms)
                hits=recalled(result['transcript'],u['terms'])
                rows.append({'utterance':u['id'],'environment':environment,'condition':condition,'language':u['language'],'expected_terms':u['terms'],'recalled_terms':hits,'recall':len(hits)/len(u['terms']),**mix,**result})
                progress(round(len(rows)/82*100))
    summary={}
    for environment in ('clean','noisy_10db'):
        for condition in ('baseline','keyterms'):
            selected=[r for r in rows if r['condition']==condition and r['environment']==environment]
            expected=sum(len(r['expected_terms']) for r in selected)
            summary[f'{environment}_{condition}']={'micro_recall':sum(len(r['recalled_terms']) for r in selected)/expected,'macro_recall':sum(r['recall'] for r in selected)/len(selected),'failed':sum(r['status']!='ok' for r in selected),'samples':len(selected)}
    # Noise-only intervals are explicitly labeled as having no speaker. Use the
    # same amplitude as the 10 dB mixture, not a fabricated SNR for silent speech.
    noise_only=noisy-clean/mix['normalization']
    noise_only=np.tile(noise_only,math.ceil(30*16000/len(noise_only)))[:30*16000]
    silero_triggers=await count_silero_triggers(noise_only)
    false_triggers={}
    for language in ('mr-IN','hi-IN'):
        result=await recognize_audio(noise_only,language,[])
        false_triggers[language]={'duration_seconds':30,'provider_vad_starts':result['speech_starts'],'provider_triggers_per_minute':result['speech_starts']*2,'silero_vad_starts':silero_triggers,'silero_triggers_per_minute':silero_triggers*2,'status':result['status'],'source':'Labeled noise-only audio at the same RMS as the noisy mixture; no final transcript is expected','device_echo_false_triggers':'NOT RUN — requires device acoustic suite'}
    progress(100)
    return {'rows':rows,'summary':summary,'seed':corpus.get('seed',20261218),'dataset_license':corpus['license'],'snr_db':10,'audible_ttfa':'NOT RUN','audible_cutoff':'NOT RUN','false_triggers':false_triggers,'stale_audio':'NOT RUN — loopback required','models':{'stt':'saaras:v4','llm':'sarvam-105b','tts':'bulbul:v4-flash'}}

async def count_silero_triggers(audio,profile='classroom'):
    from livekit import rtc
    from livekit.agents import vad
    from livekit.plugins import silero
    from audio_config import load_voice_vad
    detector=await asyncio.to_thread(load_voice_vad,profile)
    count=0
    async with aclosing(detector.stream()) as stream:
        async def send():
            for offset in range(0,len(audio),320):
                pcm=(np.clip(audio[offset:offset+320],-1,1)*32767).astype('<i2').tobytes()
                stream.push_frame(rtc.AudioFrame(pcm,16000,1,len(pcm)//2))
                await asyncio.sleep(0)
            stream.end_input()
        async def receive():
            nonlocal count
            async for event in stream:
                if event.type==vad.VADEventType.START_OF_SPEECH:count+=1
        await asyncio.gather(send(),receive())
    # Silero VAD itself has no close method; its inference stream owns cleanup.
    return count

def report(job):
    data=job.get('results') or {}
    return ('# Anuvad AI — EVAL_REPORT\n\n'
            f"Run: {job.get('run_id','CLI')} · status: {job.get('status','NOT RUN')}\n\n"
            'Targets: audible TTFA p50 <900 ms / p95 <1500 ms; audible cutoff <300 ms; zero stale audio.\n\n'
            'Percentiles: nearest rank; server and Android timestamps are never subtracted. STT finalization is a same-server-clock proxy, not audible TTFA. Failed/time-out recognition rows remain in recall denominators.\n\n'
            '```json\n'+json.dumps({k:v for k,v in data.items() if k!='rows'},ensure_ascii=False,indent=2)+'\n```\n\n'
            'Limits: acoustic end-to-end latency, interruption, classroom false triggers and stale audio require separate device captures. Record hardware, app/backend versions, deployment region, commit SHA, consent/license and capture provenance alongside these results.\n')

async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--manifest',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    load_dotenv(Path(__file__).with_name('.env'))
    data=await run_evaluation(args.manifest.resolve())
    args.output.mkdir(parents=True,exist_ok=True)
    (args.output/'results.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf8')
    with (args.output/'results.csv').open('w',newline='',encoding='utf8') as file:
        writer=csv.DictWriter(file,fieldnames=list(data['rows'][0]))
        writer.writeheader();writer.writerows(data['rows'])
    (args.output/'EVAL_REPORT.md').write_text(report({'status':'complete','results':data}),encoding='utf8')

if __name__=='__main__':
    asyncio.run(main())

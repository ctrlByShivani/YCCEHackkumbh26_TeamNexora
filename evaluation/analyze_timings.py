"""Import real acoustic/loopback measurements; never infer audible times from server logs."""
import argparse
import csv
import json
import math
from pathlib import Path

def nearest(values,p):
    values=sorted(values)
    return values[max(0,math.ceil(len(values)*p)-1)] if values else None

def analyze(rows):
    ids=[r['utterance_id'] for r in rows]
    if len(ids)!=len(set(ids)):
        raise ValueError('One measurement row per utterance; duplicates are not independent samples.')
    ttfa=[];cutoff=[];failed=0;stale=0
    for row in rows:
        if not row.get('clock_domain') or not row.get('provenance'):
            raise ValueError('Every row needs a single monotonic clock domain and acoustic/loopback capture provenance.')
        if row.get('status')!='ok':
            failed+=1
            continue
        if row.get('speech_end_ns') and row.get('first_audible_ns'):
            value=(int(row['first_audible_ns'])-int(row['speech_end_ns']))/1e6
            if value<0:raise ValueError('First audible time precedes speech end; inspect alignment.')
            ttfa.append(value)
        if row.get('speech_start_ns') and row.get('silence_ns'):
            value=(int(row['silence_ns'])-int(row['speech_start_ns']))/1e6
            if value<0:raise ValueError('Silence precedes speech start; inspect alignment.')
            cutoff.append(value)
        if row.get('stale_audio_frames'):
            count=int(row['stale_audio_frames'])
            if count<0:raise ValueError('Stale frame counts must be nonnegative.')
            stale+=count
    p50=nearest(ttfa,.5);p95=nearest(ttfa,.95)
    return {'source':'user-supplied acoustic/loopback annotations','percentile_method':'nearest_rank','attempted':len(rows),'failed':failed,'ttfa_samples':len(ttfa),'ttfa_p50_ms':p50,'ttfa_p95_ms':p95,'cutoff_samples':len(cutoff),'cutoff_max_ms':max(cutoff) if cutoff else None,'stale_audio_frames':stale if cutoff else None,'ttfa_target_met':len(ttfa)>=20 and failed==0 and p50<900 and p95<1500,'cutoff_target_met':bool(cutoff) and failed==0 and max(cutoff)<300 and stale==0}

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('csv',type=Path)
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    with args.csv.open(encoding='utf8',newline='') as file:
        result=analyze(list(csv.DictReader(file)))
    args.output.write_text(json.dumps(result,indent=2),encoding='utf8')

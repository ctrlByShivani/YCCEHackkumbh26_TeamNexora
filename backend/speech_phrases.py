"""Bounded multilingual clause release for the existing streaming Sarvam adapter.
Flush at punctuation instead of waiting for its English sentence look-ahead.
Numbers, programming identifiers and the original spoken text stay intact.
"""
import re

class SpeechPhrases:
    def __init__(self):self.pending=''
    def push(self,text):
        self.pending+=text
        out=[]
        while self.pending:
            cut=0
            for i,char in enumerate(self.pending):
                before=self.pending[:i+1]
                if char in '।॥!?\n':cut=i+1;break
                if char=='.':
                    if i>0 and self.pending[i-1].isdigit():continue
                    if re.search(r'\b(?:e\.g|i\.e|Dr|Mr|Mrs|Prof|vs|etc)\.$',before,re.I):continue
                    if i+1==len(self.pending) or self.pending[i+1].isspace():cut=i+1;break
                if char in ',;:' and len(before.strip())>=32 and not (i>0 and self.pending[i-1].isdigit()):cut=i+1;break
            if not cut:
                if len(self.pending)>240:
                    cut=self.pending.rfind(' ',0,241)
                    if cut<1:cut=240
                else:break
            chunk,self.pending=self.pending[:cut],self.pending[cut:]
            if chunk.strip():out.append(chunk)
        return out
    def finish(self):
        value=self.pending;self.pending=''
        return [value] if value.strip() else []

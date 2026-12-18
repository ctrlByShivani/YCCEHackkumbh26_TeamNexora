"""Native engine clause streaming, reusing the existing Sarvam socket pool.

The installed LiveKit Sarvam adapter closes its AudioEmitter on the first flush
completion, so multiple clause flushes lose later audio. This adapter forwards
every actual PCM chunk, with bounded text input and cancellation-owned sockets.
"""
import asyncio,contextlib,json
from types import SimpleNamespace
import aiohttp
from livekit import rtc
from ed02.providers import TTSPool,TTSSocket,TTS_URL

class NativePool(TTSPool):
    def __init__(self,http,key,speaker):
        self.speaker=speaker
        super().__init__(http,SimpleNamespace(api_key=key,tts_model='bulbul:v4-flash',tts_pace=1.0,tts_pool_size=1))
    async def _connect(self,lang):
        ws=await self.http.ws_connect(TTS_URL+'?model=bulbul:v4-flash&send_completion_event=true',
            headers={'api-subscription-key':self.s.api_key},heartbeat=15,
            timeout=aiohttp.ClientWSTimeout(ws_receive=12,ws_close=3))
        try:
            await ws.send_str(json.dumps({'type':'config','data':{'target_language_code':lang,
                'speaker':self.speaker,'pace':1.0,'speech_sample_rate':16000,'output_audio_codec':'linear16',
                'min_buffer_size':30,'max_chunk_length':100}}))
        except BaseException:
            await ws.close();raise
        return TTSSocket(ws,lang)

class NativeTTS:
    def __init__(self,http,key,language,speaker):
        self.pool=NativePool(http,key,speaker);self.language=language
    def prewarm(self):self.pool.warm(self.language)
    def stream(self):return ClauseStream(self)
    async def aclose(self):
        tasks=list(self.pool._tasks)
        await self.pool.close()
        await asyncio.gather(*tasks,return_exceptions=True)

class ClauseStream:
    def __init__(self,owner):
        self.owner=owner;self.input=asyncio.Queue(maxsize=24)
        self.socket=None;self.connecting=None;self.sender=None;self.error=None;self.ended=False
    async def __aenter__(self):
        self.connecting=asyncio.create_task(self.owner.pool.get(self.owner.language))
        self.sender=asyncio.create_task(self._send())
        return self
    def push_text(self,text):
        if self.ended:raise RuntimeError('Speech input already ended')
        if text.strip():self.input.put_nowait(text)
    def flush(self):pass  # Each pushed item is an already-delimited complete clause.
    def end_input(self):
        if not self.ended:self.ended=True;self.input.put_nowait(None)
    async def _send(self):
        try:
            self.socket,_=await self.connecting
            while True:
                text=await self.input.get()
                if text is None:
                    self.socket.end_input()
                    if self.socket.finished>=self.socket.sent:await self.socket.close()
                    return
                await self.socket.send(text)
        except asyncio.CancelledError:raise
        except Exception as exc:
            self.error=exc
            if self.socket:await self.socket.close()
    def __aiter__(self):return self._frames()
    async def _frames(self):
        socket,_=await self.connecting
        try:
            async for _,pcm in socket.audio():
                if self.error:raise self.error
                if len(pcm)%2:raise ValueError('Odd-length PCM received from speech provider')
                if pcm:yield SimpleNamespace(frame=rtc.AudioFrame(pcm,16000,1,len(pcm)//2))
        except ConnectionError:
            if self.error:raise self.error
            if not(socket.input_done and socket.finished>=socket.sent):raise
        if self.error:raise self.error
    async def __aexit__(self,*args):
        for task in (self.sender,self.connecting):
            if task and not task.done():task.cancel()
        await asyncio.gather(*[t for t in (self.sender,self.connecting) if t],return_exceptions=True)
        if self.socket is None and self.connecting and not self.connecting.cancelled() and self.connecting.exception() is None:
            self.socket,_=self.connecting.result()
        if self.socket:await self.socket.close()

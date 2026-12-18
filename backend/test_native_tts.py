import asyncio
from types import SimpleNamespace
import numpy as np
import pytest
from native_tts import ClauseStream

class Socket:
    def __init__(self):self.sent=0;self.finished=0;self.input_done=False;self.closed=False;self.q=asyncio.Queue()
    async def send(self,text):
        self.sent+=1
        self.q.put_nowait(np.full(320,self.sent,dtype='<i2').tobytes());self.q.put_nowait('final')
    def end_input(self):self.input_done=True
    async def close(self):self.closed=True;self.q.put_nowait(None)
    async def audio(self):
        while True:
            packet=await self.q.get()
            if packet is None:raise ConnectionError('closed test socket')
            if packet=='final':
                self.finished+=1
                if self.input_done and self.finished>=self.sent:return
            else:yield self.finished,packet

def owner(socket):
    async def get(_):return socket,True
    return SimpleNamespace(pool=SimpleNamespace(get=get),language='mr-IN')

def test_later_clause_survives_first_flush_completion():
    async def run():
        socket=Socket();frames=[]
        async with ClauseStream(owner(socket)) as stream:
            async def collect():
                async for output in stream:frames.append(bytes(output.frame.data))
            task=asyncio.create_task(collect())
            stream.push_text('पहिले वाक्य।');stream.flush()
            await asyncio.sleep(.02)
            assert socket.finished==1 and len(frames)==1 and not task.done()
            stream.push_text('दुसरे वाक्य।');stream.flush();stream.end_input()
            await asyncio.wait_for(task,1)
            assert len(frames)==2 and frames[0]!=frames[1]
        assert socket.closed
    asyncio.run(run())

def test_cancellation_closes_owned_connection_and_sender():
    async def run():
        socket=Socket()
        async with ClauseStream(owner(socket)) as stream:
            await asyncio.sleep(.01)
            assert not socket.closed
        assert socket.closed and stream.sender.done()
    asyncio.run(run())

def test_send_failure_propagates_instead_of_silent_hang():
    async def run():
        socket=Socket()
        async def fail(_):raise RuntimeError('synthetic provider failure')
        socket.send=fail
        async with ClauseStream(owner(socket)) as stream:
            stream.push_text('A complete sentence.');stream.end_input()
            with pytest.raises(RuntimeError,match='synthetic provider failure'):
                async with asyncio.timeout(1):
                    async for _ in stream:pass
    asyncio.run(run())

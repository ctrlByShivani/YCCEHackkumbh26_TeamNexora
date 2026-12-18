"""Private maintenance probe: expose only aggregate counts, never room/user IDs."""
import asyncio,json,re,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
import server
from livekit import api
async def main():
    async with asyncio.timeout(10):
        async with api.LiveKitAPI() as client:
            response=await client.room.list_rooms(api.ListRoomsRequest())
            rooms=[r for r in response.rooms if re.fullmatch(r'anuvad-[a-f0-9]{32}',r.name)]
            print(json.dumps({'native_rooms':len(rooms),'native_participants':sum(r.num_participants for r in rooms)}))
asyncio.run(main())

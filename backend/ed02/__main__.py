import logging

import uvicorn

from .config import SETTINGS

if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(name)s %(levelname)s %(message)s')
    print(f'ED-02 voice engine: open http://{SETTINGS.host}:{SETTINGS.port} in Chrome/Edge')
    uvicorn.run('ed02.server:app', host=SETTINGS.host, port=SETTINGS.port, log_level='warning',
                ws_max_size=1 << 20, ws_ping_interval=20)

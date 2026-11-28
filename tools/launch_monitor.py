# Quick-launch DOM monitor on baseline db
import sys, threading, json
sys.path.insert(0, 'opencode/monitor')
from server import serve
m = serve('E:/opencode_harness_portable/projects/omh-baseline-dom-mcp',
          8765, 'vLNpek3Oaa6uznh-bBqfkxp5luXhI7pz')
print(json.dumps({'url': m.url, 'port': m.server.server_address[1]}))
with open('C:/Temp/dom_monitor_port.txt', 'w') as f:
    f.write(str(m.server.server_address[1]) + '\n')
threading.Event().wait()
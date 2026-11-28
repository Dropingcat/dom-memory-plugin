"""Minimal monitor launcher for the baseline DOM DB."""
import sys, os, json
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'opencode', 'monitor'))
from server import serve

# Write logs to a known file for debugging
log = open('C:/Temp/dom_monitor_launch.log', 'w', encoding='utf-8')
log.write('starting...\n')
log.flush()

try:
    m = serve('E:/opencode_harness_portable/projects/omh-baseline-dom-mcp',
              8765, 'vLNpek3Oaa6uznh-bBqfkxp5luXhI7pz')
    log.write(f'url: {m.url}\n')
    log.flush()
    import threading
    threading.Event().wait()
except Exception as e:
    log.write(f'ERROR: {e}\n')
    import traceback
    traceback.print_exc(file=log)
    log.flush()
log.close()
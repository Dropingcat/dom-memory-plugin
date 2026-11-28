"""Quick-launch the DOM monitor on the baseline DB."""
import sys
sys.path.insert(0, 'opencode/monitor')
from server import serve
m = serve('E:/opencode_harness_portable/projects/omh-baseline-dom-mcp',
          8765, 'vLNpek3Oaa6uznh-bBqfkxp5luXhI7pz')
print('url:', m.url)
import threading
threading.Event().wait()
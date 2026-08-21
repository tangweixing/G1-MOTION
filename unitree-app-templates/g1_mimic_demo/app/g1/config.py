# 执行文件

import os
EXECUTABLE_BIN = os.path.join(os.path.dirname(os.path.abspath(__file__)), "run_g1_ctrl.sh")

REALTIME=True

OPTIONS = [
    {"id": 1, "name": "Start", "cmd": "s", "args": []},
    # {"id": 2, "name": "Stop", "cmd": "o", "args": []},     # Add a stop command as needed.
]

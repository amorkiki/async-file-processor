import os
import socket
from uuid import uuid4

# 进程唯一身份：主机名 + pid + 随机后缀
# 加随机后缀的原因：重启后可能复用同一个 pid，旧租约不能被新进程"继承"
PROCESS_ID = f"{socket.gethostname()}:{os.getpid()}:{uuid4().hex[:6]}"

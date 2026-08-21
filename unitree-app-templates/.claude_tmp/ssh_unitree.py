#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通过 paramiko 连接 unitree@192.168.4.53,执行传入命令并打印结果。"""
import sys
import paramiko

HOST = "192.168.4.53"
USER = "unitree"
PASS = "123"
PORT = 22

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(HOST, port=PORT, username=USER, password=PASS, timeout=15,
               auth_timeout=15, banner_timeout=15, allow_agent=False, look_for_keys=False)

commands = sys.argv[1:] or ["echo connected; whoami; hostname; uname -a; cat /etc/os-release | head -2"]
for cmd in commands:
    print(f"########## CMD: {cmd}")
    stdin, stdout, stderr = client.exec_command(cmd, timeout=30)
    out = stdout.read().decode(errors="replace")
    err = stderr.read().decode(errors="replace")
    if out.strip():
        print(out.rstrip())
    if err.strip():
        print("[stderr]", err.rstrip())
    print()

client.close()

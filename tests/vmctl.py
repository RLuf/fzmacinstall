#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""Controla remotamente a VM de teste do fzmacinstall (tela, teclado e mouse).

Uso: SSHPASS=... vmctl.py [--dir DIR] COMANDO...
  shot ARQUIVO.png       salva a tela
  wait SEGUNDOS          espera
  key K [K...]           teclas no formato do QEMU (ret, ctrl-f2, meta_l-q)
  type TEXTO             digita um texto
  click X Y              clique absoluto em pixels da tela
  mon COMANDO            comando HMP, imprime a resposta
Os comandos rodam em sequência; variáveis: VM_HOST, VM_PORT, VM_USER.
"""
import json
import os
import struct
import subprocess
import sys
import time
import zlib

try:
    import paramiko
except ImportError:
    paramiko = None

KEYS = {" ": "spc", "-": "minus", "=": "equal", ".": "dot", ",": "comma",
        "/": "slash", ";": "semicolon", "'": "apostrophe", "\n": "ret",
        "\\": "backslash", "[": "bracket_left", "]": "bracket_right", "`": "grave_accent"}
SHIFT = {"_": "minus", "+": "equal", ":": "semicolon", '"': "apostrophe", "?": "slash",
         "|": "backslash", "<": "comma", ">": "dot", "!": "1", "@": "2", "#": "3", "$": "4",
         "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0", "~": "grave_accent"}


def key_for(ch):
    if ch.isalpha() and ch.isupper():
        return "shift-" + ch.lower()
    if ch.isalnum():
        return ch
    if ch in SHIFT:
        return "shift-" + SHIFT[ch]
    if ch in KEYS:
        return KEYS[ch]
    raise SystemExit("caractere sem mapeamento: %r" % ch)


def ppm_to_png(data, path):
    parts, pos = [], 0
    while len(parts) < 4:
        end = pos
        while data[end] not in b" \n\t\r":
            end += 1
        parts.append(data[pos:end])
        pos = end + 1
    width, height = int(parts[1]), int(parts[2])
    raw = data[pos:]
    rows = b"".join(b"\0" + raw[y * width * 3:(y + 1) * width * 3] for y in range(height))

    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(
            ">I", zlib.crc32(tag + body) & 0xffffffff)

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))
    return width, height


class Vm:
    def __init__(self, directory):
        self.dir = directory
        self.local = os.environ.get("VM_LOCAL") == "1"
        self.size = (1024, 768)
        if not self.local:
            self.ssh = paramiko.SSHClient()
            self.ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
            self.ssh.connect(os.environ.get("VM_HOST", "192.168.0.24"),
                             port=int(os.environ.get("VM_PORT", "31052")),
                             username=os.environ.get("VM_USER", "root"),
                             password=os.environ["SSHPASS"], timeout=15,
                             allow_agent=False, look_for_keys=False)

    def run(self, command, stdin_text=None):
        if self.local:
            done = subprocess.run(["sudo", "-n", "bash", "-c", command], input=(stdin_text or "").encode(),
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120)
            return done.stdout.decode("utf-8", "replace")
        i, o, e = self.ssh.exec_command(command, timeout=120)
        if stdin_text is not None:
            i.write(stdin_text)
            i.channel.shutdown_write()
        return o.read().decode("utf-8", "replace") + e.read().decode("utf-8", "replace")

    def read_file(self, path):
        if self.local:
            return subprocess.run(["sudo", "-n", "cat", path], stdout=subprocess.PIPE, check=True).stdout
        sftp = self.ssh.open_sftp()
        with sftp.open(path, "rb") as f:
            data = f.read()
        sftp.close()
        return data

    def hmp(self, command):
        return self.run("socat -T2 - UNIX-CONNECT:%s/monitor.sock" % self.dir, command + "\n")

    def shot(self, path):
        remote = "/tmp/fzmac-shot.ppm"
        self.hmp("screendump " + remote)
        time.sleep(1)
        data = self.read_file(remote)
        self.size = ppm_to_png(data, path)
        print("tela %dx%d -> %s" % (self.size[0], self.size[1], path))

    def keys(self, names, delay=0.08):
        script = "\n".join("sendkey " + n for n in names) + "\n"
        self.run("(while IFS= read -r l; do echo \"$l\"; sleep %s; done) | socat -T2 - UNIX-CONNECT:%s/monitor.sock >/dev/null"
                 % (delay, self.dir), script)

    def click(self, x, y):
        self.hmp("screendump /tmp/fzmac-size.ppm")
        time.sleep(0.5)
        header = self.run("head -c 20 /tmp/fzmac-size.ppm | sed -n 2p")
        width, height = [int(v) for v in header.split()[:2]]
        ax, ay = int(x * 32767 / (width - 1)), int(y * 32767 / (height - 1))

        def move():
            return {"execute": "input-send-event", "arguments": {"events": [
                {"type": "abs", "data": {"axis": "x", "value": ax}},
                {"type": "abs", "data": {"axis": "y", "value": ay}}]}}

        def button(down):
            return {"execute": "input-send-event", "arguments": {"events": [
                {"type": "btn", "data": {"down": down, "button": "left"}}]}}

        lines = [{"execute": "qmp_capabilities"}, move(), move(), button(True), button(False)]
        text = "\n".join(json.dumps(line) for line in lines) + "\n"
        self.run("(while IFS= read -r l; do echo \"$l\"; sleep 0.25; done) | socat -T3 - UNIX-CONNECT:%s/qmp.sock >/dev/null" % self.dir, text)


def main():
    args = sys.argv[1:]
    directory = os.environ.get("VM_DIR", "/var/tmp/fzmacinstall/boot-test")
    if args and args[0] == "--dir":
        directory = args[1]
        args = args[2:]
    vm = Vm(directory)
    while args:
        cmd = args.pop(0)
        if cmd == "shot":
            vm.shot(args.pop(0))
        elif cmd == "wait":
            time.sleep(float(args.pop(0)))
        elif cmd == "type":
            vm.keys([key_for(c) for c in args.pop(0)])
        elif cmd == "click":
            x, y = float(args.pop(0)), float(args.pop(0))
            vm.click(x, y)
        elif cmd == "mon":
            print(vm.hmp(args.pop(0)))
        elif cmd == "key":
            names = []
            while args and args[0] not in ("shot", "wait", "type", "click", "mon", "key"):
                names.append(args.pop(0))
            vm.keys(names)
        else:
            raise SystemExit("comando desconhecido: " + cmd)


if __name__ == "__main__":
    main()

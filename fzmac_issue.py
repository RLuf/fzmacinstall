#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only | Copyright (C) 2026 Roger Luft <https://github.com/RLuf> | https://github.com/RLuf/fzmacinstall
"""fzmac_issue.py: monta o pacote de diagnóstico e o link de uma issue já preenchida. É opcional.

Nada é enviado sozinho. O programa cria um arquivo .zip e mostra um endereço; quem abre a página, anexa o
arquivo e envia é o usuário.

Uso:
  fzmac_issue.py pack [--efi PASTA] [--workdir PASTA] [--profile ARQ] [--plan ARQ] [--collect]
                      [--stage TEXTO] [--note TEXTO] [--mask] [--out PASTA] [--repo DONO/REPO] [--extra CAMINHO ...]

  --efi      partição EFI do disco, já montada (de preferência só para leitura). Dela saem os registros do
             OpenCore (opencore-*.txt), os panics (panic-*.txt), o config.plist e a pasta SysReport.
  --workdir  pasta de trabalho do fzmacinstall (padrão: /var/tmp/fzmacinstall): perfil, plano e relatório do gerador.
  --collect  coleta agora o perfil de hardware desta máquina (roda o fzmac_hw.py collect).
  --mask     troca os números de série por marcas. O padrão é MANTER: o projeto pede os números para analisar.

Só biblioteca padrão; Python 3.7+.
Author: Roger Luft (with Fabio)  |  License: GPL-2.0-only
"""
import argparse
import datetime
import glob
import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import zipfile

REPO = "RLuf/fzmacinstall"       # premissa: nome do repositório ainda a confirmar por Roger Luft
MAX_LOGS = 12                    # os registros mais novos bastam e mantêm o pacote pequeno
MAX_ATTACH = 25 * 1024 * 1024    # GitHub: 25 MB por anexo que não seja imagem ou vídeo
MAX_URL = 6000                   # GitHub devolve "414 URI Too Long" acima do limite do servidor; fica bem abaixo
TEXT_EXT = (".txt", ".json", ".plist", ".log", ".md", ".panic", ".dsl")
STAGES = ["o menu do OpenCore não aparece ou vem vazio",
          "para depois de escolher a entrada no OpenCore (tela parada)",
          "kernel panic ou reinício sozinho",
          "o macOS abre, mas algo não funciona (vídeo, som, rede, Wi-Fi, Bluetooth, trackpad, USB)",
          "outro"]
WARNING = """ATENÇÃO, leia antes de escolher:
  O pacote contém NÚMEROS DE SÉRIE: o serial, o MLB, o UUID e o ROM gerados para o macOS (no config.plist e
  nos registros do OpenCore), endereços MAC das placas de rede e, na pasta SysReport, a identificação que o
  fabricante gravou na BIOS.
  O projeto pede que eles fiquem, porque ajudam na análise.
  A issue no GitHub é PÚBLICA: qualquer pessoa com o link baixa o que você anexar."""


def read_plist(path):
    with open(path, "rb") as handle:
        return plistlib.load(handle)


def copy_if(src, dest_dir, name=None):
    if src and os.path.isfile(src):
        os.makedirs(dest_dir, exist_ok=True)
        shutil.copy(src, os.path.join(dest_dir, name or os.path.basename(src)))
        return True
    return False


def run(cmd, timeout=60):
    try:
        result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout)
        return result.stdout.decode(errors="replace")
    except (OSError, subprocess.TimeoutExpired) as error:
        return "não rodou: %s\n" % error


def collect_efi(efi, pkg):
    """Copia da partição EFI só o que serve ao diagnóstico. Não grava nada nela."""
    found = []
    dest = os.path.join(pkg, "opencore")
    logs = sorted(glob.glob(os.path.join(efi, "opencore-*.txt")), key=os.path.getmtime, reverse=True)[:MAX_LOGS]
    for path in logs + sorted(glob.glob(os.path.join(efi, "panic-*.txt"))):
        copy_if(path, dest)
    found.append("%d registros do OpenCore e %d panics gravados pelo OpenCore"
                 % (len(logs), len(glob.glob(os.path.join(efi, "panic-*.txt")))))
    if copy_if(os.path.join(efi, "EFI", "OC", "config.plist"), dest):
        found.append("config.plist do OpenCore")
    if os.path.isdir(os.path.join(efi, "SysReport")):
        shutil.copytree(os.path.join(efi, "SysReport"), os.path.join(dest, "SysReport"))
        found.append("pasta SysReport (tabelas gravadas pelo OpenCore)")
    lines = []
    for root, _, files in os.walk(os.path.join(efi, "EFI")):
        for name in sorted(files):
            full = os.path.join(root, name)
            lines.append("%10d  %s" % (os.path.getsize(full), os.path.relpath(full, efi)))
    with open(os.path.join(dest, "arvore-da-EFI.txt"), "w") as handle:
        handle.write("\n".join(sorted(lines, key=lambda l: l.split("  ", 1)[1])) + "\n")
    return found


def secrets(pkg):
    """Valores a trocar quando o usuário pede: os de PlatformInfo/Generic do config.plist do pacote."""
    values = []
    path = os.path.join(pkg, "opencore", "config.plist")
    if os.path.isfile(path):
        generic = read_plist(path).get("PlatformInfo", {}).get("Generic", {})
        for key in ("SystemSerialNumber", "MLB", "SystemUUID"):
            if len(str(generic.get(key, ""))) >= 8:
                values.append(str(generic[key]))
        rom = generic.get("ROM", b"")
        if isinstance(rom, bytes) and len(rom) == 6:
            values += [rom.hex(), ":".join("%02x" % b for b in rom), "-".join("%02x" % b for b in rom)]
    return values


def mask(pkg):
    values = secrets(pkg)
    shutil.rmtree(os.path.join(pkg, "opencore", "SysReport", "SMBIOS"), ignore_errors=True)  # identificação do fabricante
    path = os.path.join(pkg, "opencore", "config.plist")
    if os.path.isfile(path):
        cfg = read_plist(path)
        generic = cfg.get("PlatformInfo", {}).get("Generic", {})
        for key in ("SystemSerialNumber", "MLB", "SystemUUID"):
            if key in generic:
                generic[key] = "<removido>"
        if "ROM" in generic:
            generic["ROM"] = bytes(6)
        with open(path, "wb") as handle:
            plistlib.dump(cfg, handle)
    mac = re.compile(r"\b((?:[0-9A-Fa-f]{2}[:-]){3})(?:[0-9A-Fa-f]{2}[:-]){2}[0-9A-Fa-f]{2}\b")
    for root, _, files in os.walk(pkg):
        for name in files:
            if not name.lower().endswith(TEXT_EXT):
                continue
            full = os.path.join(root, name)
            with open(full, "rb") as handle:
                raw = handle.read()
            # UTF-16 de verdade tem um zero a cada dois bytes desde o começo. O registro do OpenCore é texto simples
            # preenchido com zeros no fim: esse continua sendo lido byte a byte.
            wide = raw[:2] in (b"\xff\xfe", b"\xfe\xff") or (len(raw) >= 64 and raw[1:64:2] == bytes(32))
            text = raw.decode("utf-16" if wide else "latin1", errors="replace")
            for value in values:
                text = re.sub(re.escape(value), "<removido>", text, flags=re.I)
            text = mac.sub(lambda m: m.group(1) + "xx:xx:xx", text)  # fica só o fabricante da placa
            with open(full, "wb") as handle:
                handle.write(text.encode("utf-16" if wide else "latin1", errors="replace"))
    return len(values)


def build_url(repo, title, body):
    """Só title e body: labels e assignees exigem permissão no repositório e, sem ela, o GitHub mostra a página 404."""
    base = "https://github.com/%s/issues/new?" % repo
    while True:
        url = base + urllib.parse.urlencode({"title": title, "body": body})
        if len(url) <= MAX_URL or len(body) < 200:
            return url
        body = body[:len(body) * 3 // 4].rstrip() + "\n\n(texto encurtado; o resto está no RESUMO.txt do anexo)"


def pack(args):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    work = tempfile.mkdtemp(prefix="fzmac-issue-")
    pkg = os.path.join(work, "pkg")
    os.makedirs(pkg)
    here = os.path.dirname(os.path.abspath(__file__))
    found = []
    if args.efi:
        if not os.path.isdir(os.path.join(args.efi, "EFI")):
            raise SystemExit("%s não tem a pasta EFI: monte a partição EFI do disco e passe o ponto de montagem." % args.efi)
        found += collect_efi(args.efi, pkg)
    gen = os.path.join(pkg, "gerador")
    for label, path in (("perfil de hardware", args.profile or os.path.join(args.workdir, "perfil.json")),
                        ("plano do gerador", args.plan or os.path.join(args.workdir, "plano.json")),
                        ("relatório do gerador", os.path.join(args.workdir, "EFI-staged", "fzmac-relatorio.json"))):
        if copy_if(path, gen):
            found.append(label)
    if args.collect:
        os.makedirs(gen, exist_ok=True)
        with open(os.path.join(gen, "perfil-coletado-agora.json"), "w") as handle:
            handle.write(run([sys.executable, os.path.join(here, "fzmac_hw.py"), "collect"]))
        found.append("perfil de hardware coletado agora")
    diag = os.path.join(here, "fzmac_bootdiag.py")
    if args.efi and os.path.isfile(diag):  # diagnóstico de boot (proposta 05 do foco 1), se estiver instalado
        with open(os.path.join(pkg, "opencore", "diagnostico-de-boot.txt"), "w") as handle:
            handle.write(run([sys.executable, diag, "logs", "--oc", args.efi]))
        found.append("diagnóstico de boot")
    host = os.path.join(pkg, "linux")
    os.makedirs(host)
    with open(os.path.join(host, "sistema.txt"), "w") as handle:
        handle.write(run(["uname", "-a"]) + run(["sh", "-c", "cat /etc/os-release 2>/dev/null | head -4"]))
    for extra in args.extra:
        if os.path.isdir(extra):
            shutil.copytree(extra, os.path.join(pkg, "extra", os.path.basename(os.path.normpath(extra))))
        else:
            copy_if(extra, os.path.join(pkg, "extra"))
    masked = mask(pkg) if args.mask else 0
    stage = args.stage or "não informado"
    summary = ["fzmacinstall: pacote de diagnóstico criado no Linux em %s" % stamp,
               "Onde o problema aparece: %s" % stage,
               "Descrição: %s" % (args.note or "(não informada)"),
               "Números de série: %s" % ("trocados por marcas a pedido do usuário" if args.mask else "mantidos"),
               "Conteúdo: %s" % ("; ".join(found) or "só o resumo")]
    with open(os.path.join(pkg, "RESUMO.txt"), "w") as handle:
        handle.write("\n".join(summary) + "\n")
    out_dir = args.out or os.getcwd()
    os.makedirs(out_dir, exist_ok=True)
    zip_path = os.path.join(out_dir, "fzmac-issue-%s.zip" % stamp)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for root, _, files in os.walk(pkg):
            for name in sorted(files):
                full = os.path.join(root, name)
                archive.write(full, os.path.relpath(full, pkg))
    shutil.rmtree(work)
    user = os.environ.get("SUDO_UID")
    if user and os.geteuid() == 0:  # rodou com sudo: o arquivo fica com o usuário, não com o root
        os.chown(zip_path, int(user), int(os.environ.get("SUDO_GID", user)))
    size = os.path.getsize(zip_path)
    machine = ""
    for candidate in (os.path.join(args.workdir, "perfil.json"), args.profile or ""):
        try:
            with open(candidate) as handle:
                data = json.load(handle)
            machine = ("%s %s" % (data.get("vendor", ""), data.get("product", ""))).strip()
            break
        except (OSError, ValueError):
            pass
    title = "[%s] %s" % (machine or "máquina não informada", stage)
    body = "\n".join(["**Onde o problema aparece:** %s" % stage,
                      "**O que acontece:** %s" % (args.note or "(descreva aqui)"),
                      "",
                      "**Máquina:** %s" % (machine or "(informe marca e modelo)"),
                      "**Pacote:** %s" % "; ".join(found),
                      "**Números de série no pacote:** %s" % ("trocados por marcas" if args.mask else "mantidos"),
                      "",
                      "**Anexo:** arraste para esta caixa o arquivo `%s`." % os.path.basename(zip_path),
                      "",
                      "_Aberta pelo fzmac_issue.py._"])
    url = build_url(args.repo, title, body)
    print("  Pacote: %s (%d KB)%s" % (zip_path, size // 1024, "; %d valores trocados por marcas" % masked if args.mask else ""))
    if size > MAX_ATTACH:
        print("  AVISO: o GitHub aceita anexos de até 25 MB. Tire do .zip o que for maior antes de anexar.")
    print("  Agora:")
    print("    1. Abra o endereço abaixo no navegador (é preciso ter conta no GitHub).")
    print("    2. Arraste o arquivo .zip para a caixa de texto da issue.")
    print("    3. Confira o texto e envie. Se não quiser enviar, feche a página e apague o .zip.")
    print("  " + url)
    opener = shutil.which("xdg-open") or shutil.which("open")
    if opener and not args.no_open and os.geteuid() != 0:  # nunca abre navegador como root
        subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return zip_path


def main():
    parser = argparse.ArgumentParser(description="Pacote de diagnóstico e link de issue (opcional)")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("pack")
    p.add_argument("--efi", default="", help="partição EFI do disco, já montada")
    p.add_argument("--workdir", default=os.environ.get("FZ_WORKDIR", "/var/tmp/fzmacinstall"))
    p.add_argument("--profile", default="")
    p.add_argument("--plan", default="")
    p.add_argument("--collect", action="store_true", help="coleta agora o perfil desta máquina")
    p.add_argument("--stage", default="", help="onde o problema aparece")
    p.add_argument("--note", default="", help="descrição em uma linha")
    p.add_argument("--mask", action="store_true", help="troca os números de série por marcas (padrão: manter)")
    p.add_argument("--out", default="", help="pasta onde gravar o .zip (padrão: a pasta atual)")
    p.add_argument("--repo", default=os.environ.get("FZ_ISSUE_REPO", REPO))
    p.add_argument("--extra", action="append", default=[], help="arquivo ou pasta a incluir (repetível)")
    p.add_argument("--no-open", action="store_true", default=os.environ.get("FZ_ISSUE_NO_OPEN") == "1",
                   help="só mostra o endereço; não abre o navegador (ou FZ_ISSUE_NO_OPEN=1)")
    sub.add_parser("stages")
    sub.add_parser("warning")
    args = parser.parse_args()
    if args.cmd == "pack":
        pack(args)
    elif args.cmd == "stages":
        print("\n".join(STAGES))
    elif args.cmd == "warning":
        print(WARNING)
    else:
        parser.print_help()
        sys.exit(2)


if __name__ == "__main__":
    main()

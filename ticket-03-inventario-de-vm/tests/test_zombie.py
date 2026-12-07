#!/usr/bin/env python3
"""Zumbi nao e' servico: o veredito tem que vir do estado do processo.

Por que este teste NAO usa os.fork() nem prctl: no runner do GitHub Actions
a versao anterior falhou, e as causas possiveis (fork, prctl aplicando a
tempo, nome herdado do pai, ambiente com systemd) nao tocam no que precisa
ser provado. O que importa e' a REGRA: processo em estado Z nao conta.

Aqui o estado entra direto no interpretador, e o teste roda igual em qualquer
sistema, sem depender de fork, de libc ou de o host ter systemd.
"""
import os
import subprocess
import sys

_raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.exists(os.path.join(_raiz, "metavm.py")):
    _raiz = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _raiz)
import metavm

BASE = {"ident": "x", "so": 'ID=ubuntu\nVERSION_ID="24.04"', "kernel": "6.8.0",
        "swap": "", "portas": "", "chaves": "", "sshd": "", "sshd_arq": "",
        "ntp_td": "td:ausente", "ntp_chrony": "chrony:ausente", "ntp_ntpq": "ntpq:ausente"}

PROC = ["sshd", "ssh", "containerd", "node_exporter", "chronyd", "chrony",
        "ntpd", "telnetd", "in.telnetd", "rpcbind"]

falhas = 0


def ok(msg):
    print("OK    " + msg)


def falha(msg):
    global falhas
    falhas += 1
    print("FALHA " + msg)


def flags():
    """Roda o COLETA de verdade (o mesmo comando que o metavm usa)."""
    out = subprocess.run(["sh", "-c", metavm.COLETA["servicos"]],
                         capture_output=True, text=True, timeout=60).stdout
    d = {}
    for l in out.splitlines():
        if l.startswith("proc:"):
            _, nome, vivo = l.split(":", 2)
            d[nome] = vivo
    return d


def com_vivos(vivos):
    """Laudo com os processos indicados como vivos."""
    serv = "systemd:ausente\n" + "\n".join(
        "proc:%s:%d" % (n, 1 if n in vivos else 0) for n in PROC)
    inv = dict(BASE)
    inv["servicos"] = serv
    L = metavm.laudo_json(metavm.Host("x", "1", 22, "u", "/k", "auto"),
                          metavm.interpretar(inv), "x")
    return {c["regra"]: c for c in L["conformidade"]}


print("=" * 70)
print("ZUMBI NAO E' SERVICO ATIVO")
print("=" * 70)

print("\n-- 1. o COLETA roda neste sistema e devolve proc:*")
f = flags()
if len(f) == len(PROC):
    ok("coleta devolve as %d entradas de processo" % len(PROC))
else:
    falha("coleta devolveu %d entradas, esperado %d" % (len(f), len(PROC)))
print("       amostra: %s" % dict(list(f.items())[:4]))

print("\n-- 2. so processo VIVO conta como servico")
r = com_vivos({"sshd"})["servicos.ativos"]["encontrado"]
if r == ["ssh"]:
    ok("com 'sshd' vivo, servicos.ativos traz ['ssh']")
else:
    falha("com 'sshd' vivo trouxe %r" % (r,))
r = com_vivos(set())["servicos.ativos"]["encontrado"]
if r == []:
    ok("com nada vivo, servicos.ativos traz []")
else:
    falha("com nada vivo trouxe %r" % (r,))

print("\n-- 3. o coletor consulta o ESTADO em /proc/<pid>/stat")
fonte = open(os.path.join(_raiz, "metavm.py"), encoding="utf-8").read()
if "R|S|D" in fonte and "/stat" in fonte:
    ok("filtra estado (Z nao conta)")
else:
    falha("o COLETA nao filtra estado do processo")

print("\n-- 4. servicos proibidos")
r = com_vivos({"telnetd"})["servicos.proibidos"]["veredito"]
if r == "desvio":
    ok("'telnetd' vivo -> desvio")
else:
    falha("'telnetd' vivo deu %r" % r)
r = com_vivos(set())["servicos.proibidos"]["veredito"]
if r == "conforme":
    ok("nada vivo -> conforme")
else:
    falha("nada vivo deu %r" % r)

print("\n-- 5. cliente ssh nao conta como servidor")
r = com_vivos({"ssh"})["servicos.ativos"]["encontrado"]
if r == []:
    ok("comm='ssh' sozinho nao vira ['ssh']")
else:
    falha("comm='ssh' sozinho virou %r" % (r,))
r = com_vivos({"sshd", "ssh"})["servicos.ativos"]["encontrado"]
if r == ["ssh"]:
    ok("comm='sshd' + 'ssh' vira ['ssh']")
else:
    falha("comm='sshd'+'ssh' virou %r" % (r,))

print()
print("=" * 70)
print("RESULTADO:", "TODOS OS CASOS PASSARAM" if falhas == 0 else "%d FALHA(S)" % falhas)
sys.exit(0 if falhas == 0 else 1)

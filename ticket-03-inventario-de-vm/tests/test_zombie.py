#!/usr/bin/env python3
"""Zombie nao e' servico: /proc continua listando, mas o processo terminou.

No t03 do Juarez havia 25 processos com comm="sshd" em estado Z — cada conexao
de teste deixava o processo pai sem chamar wait(). O coletor antigo olhava so o
nome em /proc/<pid>/comm e contava todos como servico ativo.

Este teste cria um processo VIVO e um ZOMBIE com o mesmo tipo de nome e exige:
  vivo   -> conta (1)
  zombie -> NAO conta (0)
"""
import ctypes, importlib.util, os, sys, time

_raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.exists(os.path.join(_raiz, "metavm.py")):
    _raiz = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _raiz)
import metavm

try:
    libc = ctypes.CDLL("libc.so.6", use_errno=True)
except OSError:
    print("pulado: libc indisponivel neste sistema (teste exige Linux)")
    sys.exit(0)

PR_SET_NAME = 15


def flags():
    import subprocess
    out = subprocess.run(["sh", "-c", metavm.COLETA["servicos"]],
                         capture_output=True, text=True).stdout
    return {l.split(":")[1]: l.split(":")[2]
            for l in out.splitlines() if l.startswith("proc:")}


def cria(rot, dorme):
    pid = os.fork()
    if pid == 0:
        libc.prctl(PR_SET_NAME, rot.encode(), 0, 0, 0)
        if dorme:
            time.sleep(120)
        os._exit(0)
    return pid


falhas = 0
print("=" * 66)
print("ZOMBIE NAO E' SERVICO ATIVO")
print("=" * 66)

antes = flags()
print("\nantes: sshd=%s telnetd=%s" % (antes.get("sshd"), antes.get("telnetd")))

pv = cria("sshd", True)
pz = cria("telnetd", False)
time.sleep(2)

dur = flags()
print("\ndurante:")
print("  sshd    = %s   (processo VIVO — tem que ser 1)" % dur.get("sshd"))
print("  telnetd = %s   (ZOMBIE — tem que ser 0)" % dur.get("telnetd"))

if dur.get("sshd") != "1":
    print("  <<< FALHA: processo vivo nao foi contado")
    falhas += 1
if dur.get("telnetd") != "0":
    print("  <<< FALHA: zombie foi contado como servico")
    falhas += 1

try:
    os.kill(pv, 9)
    os.waitpid(pv, 0)
except (ProcessLookupError, ChildProcessError):
    pass
try:
    os.waitpid(pz, 0)
except ChildProcessError:
    pass
time.sleep(0.5)

dep = flags()
print("\ndepois: sshd=%s telnetd=%s" % (dep.get("sshd"), dep.get("telnetd")))
if dep.get("sshd") != "0":
    print("  <<< FALHA: processo morto continua contando")
    falhas += 1

print()
print("=" * 66)
print("RESULTADO:", "OK — vivo conta, zombie nao" if falhas == 0
      else "%d FALHA(S)" % falhas)
sys.exit(0 if falhas == 0 else 1)

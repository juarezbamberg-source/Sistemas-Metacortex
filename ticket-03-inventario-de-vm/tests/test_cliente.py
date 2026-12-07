#!/usr/bin/env python3
"""Cliente SSH: opcoes certas por cliente, sem depender de nada fora do repo.

NAO usa caminho absoluto, NAO instala fakebin, NAO escreve log em /tmp alheio:
cria um binario falso temporario dentro do proprio diretorio e o remove no fim.
Assim roda identico no sandbox, no clone e no runner do GitHub Actions.

O que trava:
  - OpenSSH recebe -T -i -p -o BatchMode (e UserKnownHostsFile = /dev/null ou NUL)
  - dbclient recebe -y -T -i -p
  - 'auto' escolhe o que existe no PATH
  - caminho absoluto e' usado como veio
"""
import os
import shutil
import stat
import sys
import tempfile

_raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.exists(os.path.join(_raiz, "metavm.py")):
    _raiz = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _raiz)
import metavm

falhas = 0


def ok(msg):
    print("OK    " + msg)


def falha(msg):
    global falhas
    falhas += 1
    print("FALHA " + msg)


def criar_falso(pasta, nome):
    """Cria um executavel que anota os argumentos recebidos num arquivo."""
    marca = os.path.join(pasta, nome + ".args")
    caminho = os.path.join(pasta, nome)
    corpo = (
        "#!/bin/sh\n"
        'for a in "$@"; do printf "%s\\n" "$a"; done > "' + marca + '"\n'
        'echo "fake-ok"\n'
    )
    with open(caminho, "w", encoding="utf-8") as f:
        f.write(corpo)
    os.chmod(caminho, os.stat(caminho).st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return caminho, marca


print("=" * 72)
print("CLIENTE SSH - opcoes por cliente")
print("=" * 72)

tmp = tempfile.mkdtemp(prefix="metavm-cli-")
try:
    ssh_falso, ssh_marca = criar_falso(tmp, "ssh")
    dbc_falso, dbc_marca = criar_falso(tmp, "dbclient")

    ambiente = dict(os.environ)
    ambiente["PATH"] = tmp + os.pathsep + ambiente.get("PATH", "")
    os.environ["PATH"] = ambiente["PATH"]

    def chamar(ssh_cmd, esperado, rotulo):
        for marca in (ssh_marca, dbc_marca):
            if os.path.exists(marca):
                os.remove(marca)
        h = metavm.Host("t", "127.0.0.1", 2222, "ethos", "/tmp/k", ssh_cmd)
        metavm.ssh_exec(h, "hostname")
        lido = ""
        for marca in (ssh_marca, dbc_marca):
            if os.path.exists(marca):
                lido = open(marca, encoding="utf-8").read()
                break
        faltando = [e for e in esperado if e not in lido]
        if faltando:
            falha("%s - faltou %r" % (rotulo, faltando))
            print("        recebeu: %r" % lido[:160])
        else:
            ok(rotulo)

    print("\n-- cliente OpenSSH")
    chamar("ssh", ["-T", "-i", "/tmp/k", "-p", "2222", "-o", "BatchMode=yes",
                   "ethos@127.0.0.1", "hostname"], "ssh recebe -T -i -p -o BatchMode")

    print("\n-- cliente dropbear")
    chamar("dbclient", ["-y", "-T", "-i", "/tmp/k", "-p", "2222",
                        "ethos@127.0.0.1", "hostname"], "dbclient recebe -y -T -i -p")

    print("\n-- 'auto' escolhe o do PATH")
    escolhido = metavm.resolver_cliente("auto")
    if os.path.basename(escolhido) in ("ssh", "dbclient"):
        ok("auto resolveu para %r" % os.path.basename(escolhido))
    else:
        falha("auto resolveu para %r" % escolhido)

    print("\n-- caminho absoluto e' respeitado")
    r = metavm.resolver_cliente(ssh_falso)
    if r == ssh_falso:
        ok("caminho absoluto usado como veio")
    else:
        falha("caminho absoluto virou %r" % r)

    print("\n-- UserKnownHostsFile aponta para o nulo do sistema")
    nulo_esp = "NUL" if os.name == "nt" else "/dev/null"
    chamar("ssh", ["UserKnownHostsFile=" + nulo_esp],
           "UserKnownHostsFile=%s" % nulo_esp)

finally:
    shutil.rmtree(tmp, ignore_errors=True)

print()
print("=" * 72)
print("RESULTADO:", "TODOS OK" if falhas == 0 else "%d falha(s)" % falhas)
sys.exit(0 if falhas == 0 else 1)

#!/usr/bin/env python3
"""Caso do t03 real: comm='ssh' vivo, 'sshd' ausente — nao pode contar como servico."""
import importlib.util, os, sys

# resolve o metavm pela raiz do ticket: funciona no clone (tests/ -> raiz) e
# tambem num checkout plano onde os dois estao lado a lado.
_raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.exists(os.path.join(_raiz, "metavm.py")):
    _raiz = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _raiz)
import metavm as m

PROC = ["sshd", "ssh", "containerd", "node_exporter", "chronyd", "chrony",
        "ntpd", "telnetd", "in.telnetd", "rpcbind"]


def rodar(rot, vivos, esperado_veredito, esperado_enc):
    serv = "systemd:ausente\n" + "\n".join(
        "proc:%s:%d" % (n, 1 if n in vivos else 0) for n in PROC)
    inv = {"ident": "x", "so": 'ID=ubuntu\nVERSION_ID="24.04"', "kernel": "6.6.87",
           "servicos": serv, "swap": "", "portas": "", "chaves": "",
           "sshd": "", "sshd_arq": "", "ntp_td": "td:sem-systemd",
           "ntp_chrony": "chrony:ausente", "ntp_ntpq": "ntpq:ausente"}
    L = m.laudo_json(m.Host("x", "1", 22, "u", "/k", "auto"), m.interpretar(inv), "x")
    c = [x for x in L["conformidade"] if x["regra"] == "servicos.ativos"][0]
    ok = c["veredito"] == esperado_veredito and c["encontrado"] == esperado_enc
    print(("OK    " if ok else "FALHA ") + rot)
    print("        veredito=%r encontrado=%r" % (c["veredito"], c["encontrado"]))
    if c.get("motivo"):
        print("        motivo=%s" % c["motivo"])
    return ok


print("=" * 74)
print("ARMADILHA comm='ssh': cliente nao e' servidor")
print("=" * 74)
r = []
r.append(rodar("comm='sshd' vivo -> conta como ssh ativo", {"sshd"}, "desvio", ["ssh"]))
r.append(rodar("comm='ssh' vivo e 'sshd' ausente -> NAO conta", {"ssh"}, "desvio", []))
r.append(rodar("os dois: 'sshd' manda", {"sshd", "ssh"}, "desvio", ["ssh"]))
r.append(rodar("nada vivo, 'ssh' ausente -> nao conta", set(), "desvio", []))
print()
print("=" * 74)
print("RESULTADO:", "TODOS OS CASOS PASSARAM" if all(r) else "%d FALHA(S)" % r.count(False))
sys.exit(0 if all(r) else 1)

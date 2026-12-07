#!/usr/bin/env python3
"""Teste dos checks de servico e NTP: nao inventar estado que nao foi coletado.

O defeito que este teste trava (apontado em 07/12/2026):

  - num host SEM systemd, `systemctl is-active` falha e o coletor antigo
    gravava "inativo" para todos os servicos. Servico realmente parado e
    servico nao-consultavel viravam a mesma coisa, e `servicos.proibidos`
    chegava a dar `conforme` sem ter olhado nada — falso conforme.
  - `timedatectl` vazio virava `nao_verificado` sem dizer por que.

Agora: tres estados por servico (active/inactive/desconhecido), verificacao por
processo em /proc quando nao ha systemd, e motivo explicito sempre que o dado
nao permite veredito.
"""
import importlib.util, os, sys

_raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.exists(os.path.join(_raiz, "metavm.py")):
    _raiz = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _raiz)
import metavm

BASE = {"ident": "x", "so": 'ID=ubuntu\nVERSION_ID="24.04"', "kernel": "6.8.0",
        "swap": "", "portas": "LISTEN 0 128 0.0.0.0:22 0.0.0.0:*",
        "chaves": "ssh-ed25519 AAA user@metacortex-platform", "sshd": "", "sshd_arq": ""}

SVC = ["ssh", "containerd", "node_exporter", "chrony", "telnet.socket", "rpcbind.socket"]
PROC = ["sshd", "ssh", "containerd", "node_exporter", "chronyd", "ntpd", "chrony",
        "telnetd", "in.telnetd", "rpcbind"]


def coletor(systemd, estados, vivos):
    linhas = ["systemd:" + ("presente" if systemd else "ausente")]
    if systemd:
        linhas += ["svc:%s:%s" % (n, estados.get(n, "inactive")) for n in SVC]
    linhas += ["proc:%s:%d" % (n, 1 if n in vivos else 0) for n in PROC]
    return "\n".join(linhas)


def ntp(td="td:ausente", chrony="chrony:ausente", ntpq="ntpq:ausente"):
    return {"ntp_td": td, "ntp_chrony": chrony, "ntp_ntpq": ntpq}


def check(nome, servicos, ntp_campos, esperados):
    inv = dict(BASE); inv["servicos"] = servicos; inv.update(ntp_campos)
    L = metavm.laudo_json(metavm.Host("x", "1", 22, "u", "/k", "auto"),
                          metavm.interpretar(inv), "x")
    falha = []
    for regra, (veredito_esp, encontrado_esp) in esperados.items():
        c = [x for x in L["conformidade"] if x["regra"] == regra][0]
        if c["veredito"] != veredito_esp:
            falha.append("%s: veredito %r, esperado %r" % (regra, c["veredito"], veredito_esp))
        elif encontrado_esp is not Ellipsis and c["encontrado"] != encontrado_esp:
            falha.append("%s: encontrado %r, esperado %r" % (regra, c["encontrado"], encontrado_esp))
        if veredito_esp == "nao_verificado" and not c.get("motivo"):
            falha.append("%s: nao_verificado SEM motivo" % regra)
    print(("OK    " if not falha else "FALHA ") + nome)
    for f in falha:
        print("        <<< " + f)
    return not falha


ATIVOS = ("active", "active", "active", "active")

r = []
print("=" * 74)
print("SERVICOS E NTP — nao inventar estado")
print("=" * 74)

r.append(check(
    "host COM systemd, tudo ativo: conforme (caso feliz)",
    coletor(True, dict(zip(SVC, ATIVOS)), set()),
    ntp(td="NTPSynchronized=yes"),
    {"servicos.ativos": ("conforme", ...), "servicos.proibidos": ("conforme", []),
     "ntp.sincronizado": ("conforme", True)}))

r.append(check(
    "host COM systemd, ssh inactive: desvio REAL",
    coletor(True, {"ssh": "inactive", "containerd": "active",
                   "node_exporter": "active", "chrony": "active"}, set()),
    ntp(td="NTPSynchronized=yes"),
    {"servicos.ativos": ("desvio", ...)}))

r.append(check(
    "host COM systemd, telnet.socket active: desvio em proibidos",
    coletor(True, dict(zip(SVC, ATIVOS)) | {"telnet.socket": "active"}, set()),
    ntp(td="NTPSynchronized=yes"),
    {"servicos.proibidos": ("desvio", ["telnet.socket"])}))

r.append(check(
    "host SEM systemd, sshd em /proc: veredito por processo, com motivo",
    coletor(False, {}, {"sshd"}),
    ntp(),
    {"servicos.ativos": ("desvio", ...), "servicos.proibidos": ("conforme", [])}))

r.append(check(
    "host SEM systemd, telnetd em /proc: NAO pode dar conforme",
    coletor(False, {}, {"sshd", "telnetd"}),
    ntp(),
    {"servicos.proibidos": ("desvio", ["telnet.socket"])}))

r.append(check(
    "host SEM systemd e nada visivel no /proc: desvio (olhou e nao ha processo)",
    coletor(False, {}, set()),
    ntp(),
    {"servicos.ativos": ("desvio", []),
     "servicos.proibidos": ("conforme", [])}))

r.append(check(
    "host SEM systemd e /proc ilegivel: nao_verificado (nao olhou)",
    "systemd:ausente",
    ntp(),
    {"servicos.ativos": ("nao_verificado", None),
     "servicos.proibidos": ("nao_verificado", None)}))

r.append(check(
    "coleta vazia (nem systemd nem /proc): nao_verificado",
    "", ntp(),
    {"servicos.ativos": ("nao_verificado", None),
     "servicos.proibidos": ("nao_verificado", None),
     "ntp.sincronizado": ("nao_verificado", None)}))

r.append(check(
    "NTP dessincronizado: desvio com a fonte no motivo",
    coletor(True, dict(zip(SVC, ATIVOS)), set()),
    ntp(td="NTPSynchronized=no"),
    {"ntp.sincronizado": ("desvio", False)}))

r.append(check(
    "sem systemd mas chrony sincronizado: conforme (chronyc responde)",
    coletor(False, {}, {"sshd", "chronyd"}),
    ntp(td="td:ausente", chrony="Leap status     : Normal"),
    {"ntp.sincronizado": ("conforme", True)}))

r.append(check(
    "sem systemd e chrony dessincronizado: desvio",
    coletor(False, {}, {"sshd", "chronyd"}),
    ntp(td="td:ausente", chrony="Leap status     : Not synchronised"),
    {"ntp.sincronizado": ("desvio", False)}))

r.append(check(
    "systemctl responde 'unknown': nao conta como ativo",
    coletor(True, {"ssh": "desconhecido", "containerd": "active",
                   "node_exporter": "active", "chrony": "active"}, set()),
    ntp(td="NTPSynchronized=yes"),
    {"servicos.ativos": ("desvio", ...)}))

print()
print("=" * 74)
print("RESULTADO:", "TODOS OS CASOS PASSARAM" if all(r)
      else "%d FALHA(S) de %d" % (r.count(False), len(r)))
sys.exit(0 if all(r) else 1)

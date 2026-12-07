#!/usr/bin/env python3
"""Teste da correcao da vaia 3: ssh.login_de_root nao pode usar texto de arquivo.

Reproduz o cenario exato relatado pela banca: Ubuntu 24.04, usuario sem sudo,
`sshd -T` falha e o arquivo tem a diretiva COMENTADA.
"""
import sys, os
# importa o metavm do diretorio PAI deste teste (tests/ -> raiz do ticket),
# funcionando tanto no clone quanto no checkout local.
_raiz = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if not os.path.exists(os.path.join(_raiz, "metavm.py")):
    _raiz = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _raiz)
import metavm

# O comentario literal do relatorio da banca
ARQ_COMENTADO = '''# the setting of "PermitRootLogin prohibit-password".
#PermitRootLogin prohibit-password'''

# Um host minimo para nao depender dos outros checks
BASE = {
    "ident": "vm-teste", "so": 'ID=ubuntu\nVERSION_ID="24.04"', "kernel": "6.8.0-45-generic",
    "servicos": "ssh:active\ncontainerd:active\nnode_exporter:active\nchrony:active\nproibido-telnet.socket:inactive\nproibido-rpcbind.socket:inactive",
    "swap": "", "portas": "State Recv-Q Send-Q Local Address:Port Peer Address:Port\nLISTEN 0 128 0.0.0.0:22 0.0.0.0:*",
    "chaves": "ssh-ed25519 AAAAC3Nza user@metacortex-platform",
    "ntp": "NTPSynchronized=yes",
}

CASOS = [
    # (nome, sshd (saida de sshd -T), sshd_arq, esperado_veredito, esperado_motivo_contem)
    ("banca: sshd -T falhou + diretiva COMENTADA",
     "", ARQ_COMENTADO, "nao_verificado", "comentada"),

    ("banca: sshd -T falhou + diretiva efetiva no arquivo (nao confirmada)",
     "", "PermitRootLogin no", "nao_verificado", "não foi possível confirmar"),

    ("sem sudo, sem nada legivel",
     "", "", "nao_verificado", "ilegível"),

    ("sshd -T funcionou: root liberado -> desvio",
     "permitrootlogin yes", "", "desvio", None),

    ("sshd -T funcionou: prohibit-password -> conforme",
     "permitrootlogin prohibit-password", "", "conforme", None),

    ("sshd -T funcionou: no -> conforme",
     "permitrootlogin no", "", "conforme", None),

    ("sshd -T funcionou: yes + arquivo comentado (o -T manda)",
     "permitrootlogin yes", ARQ_COMENTADO, "desvio", None),

    ("sshd -T funcionou sem a chave (usa o default interno do sshd)",
     "port 22\npasswordauthentication yes", "", "nao_verificado", "não define a diretiva"),

    # Achados na auditoria adversarial de 07/12: `\S+` aceitava aspa e ponto e
    # qualquer token desconhecido virava "root liberado". Agora o token e
    # restrito aos valores reais do sshd, e o resto vira motivo explicito.
    ('sshd -T devolveu valor entre aspas: nao pode virar valor',
     'permitrootlogin "yes"', "", "nao_verificado", "não reconhecido"),

    ("sshd -T devolveu valor com ponto: nao pode virar valor",
     "permitrootlogin yes.", "", "nao_verificado", "não reconhecido"),

    ('sshd -T devolveu prosa do relatorio (aspa e ponto juntos)',
     'permitrootlogin prohibit-password".', "", "nao_verificado", "não reconhecido"),

    ("sshd -T devolveu valor desconhecido: nao pode virar valor",
     "permitrootlogin yesish", "", "nao_verificado", "não reconhecido"),
]

falhas = 0
for nome, sshd, arq, vered_esp, motivo_esp in CASOS:
    inv = dict(BASE)
    inv["sshd"] = sshd
    inv["sshd_arq"] = arq
    interpretado = metavm.interpretar(inv)
    conf = metavm.conferir(interpretado)
    c = [x for x in conf if x["regra"] == "ssh.login_de_root"][0]

    ok_v = c["veredito"] == vered_esp
    ok_m = True
    if motivo_esp:
        ok_m = motivo_esp.lower() in (c.get("motivo") or "").lower()
    # o campo 'encontrado' nunca pode carregar texto de veredito nem o comentario cru
    ok_e = c["encontrado"] in (True, False, None)

    status = "OK  " if (ok_v and ok_m and ok_e) else "FALHA"
    if status == "FALHA":
        falhas += 1
    print(f"{status} {nome}")
    print(f"      veredito={c['veredito']!r} (esperado {vered_esp!r}) | encontrado={c['encontrado']!r}")
    if c.get("motivo"):
        print(f"      motivo: {c['motivo'][:96]}")
    if not ok_v:
        print("      <<< veredito divergente")
    if not ok_m:
        print(f"      <<< motivo nao contem {motivo_esp!r}")
    if not ok_e:
        print("      <<< encontrado carrega texto indevido")
    print()

print("=" * 66)
print("RESULTADO:", "TODOS OS CASOS PASSARAM" if falhas == 0 else f"{falhas} FALHA(S)")
sys.exit(1 if falhas else 0)

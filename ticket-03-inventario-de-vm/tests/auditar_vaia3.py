#!/usr/bin/env python3
"""Auditoria adversarial da vaia 3 contra o metavm.py PUBLICADO no repo.

Nao testa o que eu acho que o codigo faz: alimenta `interpretar()` com as
entradas hostis e le o veredito que a `conferir()` produz.
"""
import importlib.util, json, os, sys

# resolve o metavm: argumento, ou o irmao/pai deste arquivo (roda no clone)
_aqui = os.path.dirname(os.path.abspath(__file__))
if len(sys.argv) > 1:
    CAMINHO = sys.argv[1]
elif os.path.exists(os.path.join(_aqui, "metavm.py")):
    CAMINHO = os.path.join(_aqui, "metavm.py")
else:
    CAMINHO = os.path.join(os.path.dirname(_aqui), "metavm.py")
spec = importlib.util.spec_from_file_location("mv", CAMINHO)
mv = importlib.util.module_from_spec(spec)
# Python 3.13+/3.14: dataclass precisa do modulo em sys.modules para resolver
# as anotacoes (cls.__module__). Sem isso: AttributeError em dataclasses.py.
sys.modules["mv"] = mv
spec.loader.exec_module(mv)

COMENTARIO = '# the setting of "PermitRootLogin prohibit-password".'


def inventario(sshd: str, sshd_arq: str) -> dict:
    """Inventario minimo no formato que interpretar() espera."""
    return {
        "so": "ID=ubuntu\nVERSION_ID=\"24.04\"\n",
        "kernel": "6.8.0-45-generic",
        "servicos": "ssh:active\ncontainerd:active\nnode_exporter:active\nchrony:active\n",
        "swap": "",
        "portas": "LISTEN 0 128 0.0.0.0:22 0.0.0.0:*",
        "chaves": "ssh-ed25519 AAAAC3 host@metacortex-platform",
        "sshd": sshd,
        "sshd_arq": sshd_arq,
        "ntp": "NTPSynchronized=yes",
    }


def check(rotulo, sshd, sshd_arq, esperado_veredito, esperado_encontrado):
    inv = mv.interpretar(inventario(sshd, sshd_arq))
    conf = mv.laudo_json(mv.Host("x", "1.2.3.4", 22, "ethos", "/k", "auto"), inv, "x")["conformidade"]
    c = [x for x in conf if x["regra"] == "ssh.login_de_root"][0]
    ok = (c["veredito"] == esperado_veredito) and (c["encontrado"] == esperado_encontrado)
    if esperado_veredito == "nao_verificado":
        ok = ok and bool(c.get("motivo"))
    print(f"{'OK  ' if ok else 'FALHA'} {rotulo}")
    print(f"      veredito={c['veredito']!r} encontrado={c['encontrado']!r}")
    if c.get("motivo"):
        print(f"      motivo={c['motivo'][:78]}")
    return ok


print("=" * 72)
print("AUDITORIA VAIA 3 — metavm.py PUBLICADO")
print(CAMINHO)
print("=" * 72)

r = []
print("\n--- A. O CENARIO EXATO DO RELATO (Ubuntu 24.04, sem sudo) ---")
r.append(check("sshd -T falhou (vazio) + arquivo so com o comentario",
               "", COMENTARIO, "nao_verificado", None))

print("\n--- B. O COMANDO ANTIGO TERIA DADO 'desvio'? (prova da regressao) ---")
# o comando antigo: sshd -T || grep arquivo | tail -1  -> devolve o comentario
antigo = COMENTARIO
import re
m = re.search(r'permitrootlogin\s+(\S+)', antigo, re.I)
capturado = m.group(1) if m else None
print(f"      o regex antigo capturava: {capturado!r}")
print(f"      estava na lista de seguros? {capturado.lower() in ('no','prohibit-password','without-password','forced-commands-only') if capturado else None}")
print(f"      => veredito antigo seria: {'desvio' if capturado and capturado.lower() not in ('no','prohibit-password','without-password','forced-commands-only') else 'conforme'}")

print("\n--- C. CANAL DO ARQUIVO NUNCA VIRA VALOR ---")
r.append(check("arquivo diz 'PermitRootLogin yes' mas sshd -T falhou",
               "", "PermitRootLogin yes", "nao_verificado", None))
r.append(check("arquivo diz 'PermitRootLogin no' mas sshd -T falhou",
               "", "PermitRootLogin no", "nao_verificado", None))
r.append(check("arquivo tem as duas formas, sshd -T falhou",
               "", "PermitRootLogin yes\n" + COMENTARIO, "nao_verificado", None))

print("\n--- D. sshd -T RESPONDEU: vale o valor dele ---")
r.append(check("sshd -T: yes", "permitrootlogin yes", COMENTARIO, "desvio", True))
r.append(check("sshd -T: prohibit-password", "permitrootlogin prohibit-password", "", "conforme", False))
r.append(check("sshd -T: without-password", "permitrootlogin without-password", "", "conforme", False))
r.append(check("sshd -T: no", "permitrootlogin no", "", "conforme", False))
r.append(check("sshd -T: yes IGNORA comentario do arquivo", "permitrootlogin yes", COMENTARIO, "desvio", True))

print("\n--- E. CASOS DE BORDA DA ASPA/PONTO (o defeito do regex) ---")
r.append(check("comentario com aspas (nao pode virar valor)",
               "", COMENTARIO, "nao_verificado", None))
r.append(check("sshd -T devolve a linha comentada (host estranho)",
               COMENTARIO, "", "nao_verificado", None))
r.append(check("sshd -T com 'prohibit-password\".' de lixo",
               'permitrootlogin prohibit-password".', "", "nao_verificado", None))
r.append(check("sshd -T com valor entre aspas",
               'permitrootlogin "yes"', "", "nao_verificado", None))
r.append(check("sshd -T com valor e ponto final",
               "permitrootlogin yes.", "", "nao_verificado", None))
r.append(check("sshd -T com token desconhecido (yesish)",
               "permitrootlogin yesish", "", "nao_verificado", None))
r.append(check("sshd -T com caixa alta (YEs) - deve valer",
               "permitrootlogin YEs", "", "desvio", True))

print("\n--- F. NADA COLETADO ---")
r.append(check("sshd e arquivo vazios", "", "", "nao_verificado", None))
r.append(check("sshd_arq ausente do inventario", "", None, "nao_verificado", None))

print("\n" + "=" * 72)
print(f"RESULTADO: {sum(r)}/{len(r)} casos OK")
sys.exit(0 if all(r) else 1)

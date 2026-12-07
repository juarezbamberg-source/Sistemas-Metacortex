#!/usr/bin/env python3
"""Regressao: `conforme` exige ausencia COMPROVADA.

A vaia 3 cobrou um caso so' (ssh.login_de_root lendo o comentario do arquivo).
Ao procurar a mesma familia no resto do inventario apareceram mais tres regras
que davam `conforme` sem ter conseguido olhar:

  servicos.proibidos              -> telnet.socket em estado `desconhecido`
  portas.somente_rede_interna     -> `ss`/`netstat` nao retornaram nada
  chaves_ssh.emitidas_por         -> authorized_keys ilegivel vs lido-e-vazio
                                     eram tratados como a mesma coisa

Este teste fixa as quatro.
"""
import sys, importlib.util, os

AQUI = os.path.dirname(os.path.abspath(__file__))
CAM = os.path.join(os.path.dirname(AQUI), "metavm.py")
spec = importlib.util.spec_from_file_location("metavm", CAM)
mv = importlib.util.module_from_spec(spec)
sys.modules["metavm"] = mv
spec.loader.exec_module(mv)

BASE = {"so": 'ID=ubuntu\nVERSION_ID="24.04"', "kernel": "6.8.0",
        "sshd": "permitrootlogin prohibit-password\n",
        "servicos": "systemd:ausente\nproc:sshd:1",
        "portas": 'LISTEN 0 128 0.0.0.0:22 0.0.0.0:* users:(("sshd",pid=1,fd=3))',
        "chaves": "ssh-ed25519 AAAA user@metacortex-platform"}

COMENT = '# the setting of "PermitRootLogin prohibit-password".'

def veredito(inv, regra):
    interp = mv.interpretar(inv)
    # conferir() espera o inventario JA interpretado; o texto cru de 'chaves'
    # chega por interpretar() em 'chaves_legivel'
    c = [x for x in mv.conferir(interp) if x["regra"] == regra][0]
    return c["veredito"], c.get("motivo")

FALHAS = []
def caso(nome, inv, regra, esperado):
    v, motivo = veredito(inv, regra)
    ok = v == esperado and (motivo if esperado == "nao_verificado" else True)
    print(f"  {'OK  ' if ok else 'FALHA'} {nome}")
    print(f"        {regra}: {v!r} (esperado {esperado!r})")
    if motivo: print(f"        motivo: {motivo[:96]}")
    if not ok: FALHAS.append(nome)

print("=" * 78)
print("1. ssh.login_de_root — o relato da banca (sshd -T falha, usuario sem sudo)")
print("=" * 78)
caso("sshd -T falhou; unica ocorrencia e' o COMENTARIO",
     {**BASE, "sshd": "", "sshd_arq": COMENT + "\n"}, "ssh.login_de_root", "nao_verificado")
caso("sshd -T falhou; arquivo ilegivel tambem",
     {**BASE, "sshd": "", "sshd_arq": ""}, "ssh.login_de_root", "nao_verificado")
caso("sshd -T falhou; diretiva ativa (nao da para provar o efetivo)",
     {**BASE, "sshd": "", "sshd_arq": "PermitRootLogin no\n"}, "ssh.login_de_root", "nao_verificado")
caso("sshd -T respondeu prohibit-password (padrao Ubuntu)",
     {**BASE}, "ssh.login_de_root", "conforme")
caso("sshd -T respondeu yes",
     {**BASE, "sshd": "permitrootlogin yes\n"}, "ssh.login_de_root", "desvio")

print("=" * 78)
print("2. servicos.proibidos — systemctl nao soube informar")
print("=" * 78)
caso("telnet.socket 'desconhecido' NAO pode virar conforme",
     {**BASE, "servicos": "systemd:presente\nsvc:ssh:active\nsvc:telnet.socket:desconhecido"},
     "servicos.proibidos", "nao_verificado")
caso("telnetd VIVO em /proc",
     {**BASE, "servicos": "systemd:ausente\nproc:sshd:1\nproc:telnetd:1"},
     "servicos.proibidos", "desvio")
caso("telnet.socket inactive (ausencia comprovada)",
     {**BASE, "servicos": "systemd:presente\nsvc:ssh:active\nsvc:telnet.socket:inactive"},
     "servicos.proibidos", "conforme")

print("=" * 78)
print("3. portas.somente_rede_interna — ss/netstat mudos")
print("=" * 78)
caso("sem saida de ss/netstat",
     {**BASE, "portas": ""}, "portas_em_escuta.somente_rede_interna", "nao_verificado")
caso("443 so em localhost",
     {**BASE, "portas": 'State Recv-Q Send-Q Local\n'
                        'LISTEN 0 128 127.0.0.1:443 0.0.0.0:* users:(("x",pid=2,fd=4))'},
     "portas_em_escuta.somente_rede_interna", "conforme")

print("=" * 78)
print("4. chaves_ssh — ilegivel != lido-e-vazio")
print("=" * 78)
caso("authorized_keys ilegivel (marca sem-arquivo)",
     {**BASE, "chaves": "sem-arquivo"}, "chaves_ssh.emitidas_por", "nao_verificado")
caso("authorized_keys lido, so' comentarios",
     {**BASE, "chaves": "# chave revogada"}, "chaves_ssh.emitidas_por", "desvio")
caso("authorized_keys ilegivel (marca sem-arquivo)",
     {**BASE, "chaves": "sem-arquivo"}, "chaves_ssh.emitidas_por", "nao_verificado")

print("=" * 78)
print("RESULTADO:", "TODOS OS CASOS PASSARAM" if not FALHAS else f"{len(FALHAS)} FALHA(S): {FALHAS}")
print("=" * 78)
sys.exit(1 if FALHAS else 0)

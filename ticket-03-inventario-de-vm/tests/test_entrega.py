#!/usr/bin/env python3
"""Validacao final da entrega a banca — o que o avaliador vai tocar.

Roda contra um clone limpo do repositorio e verifica:
  1. os 4 tickets tem README e os links relativos resolvem
  2. os testes do T03 passam
  3. o laudo documenta as devolutivas
  4. nenhuma afirmacao do README aponta para arquivo inexistente
  5. os laudos versionados respeitam o contrato
"""
import json
import os
import re
import subprocess
import sys

# raiz do repo: este arquivo fica em ticket-03-inventario-de-vm/tests/
_aqui = os.path.dirname(os.path.abspath(__file__))
REPO = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.dirname(_aqui))

falhas = 0
avisos = 0


def ok(m):
    print("  OK    " + m)


def falha(m):
    global falhas
    falhas += 1
    print("  FALHA " + m)


def aviso(m):
    global avisos
    avisos += 1
    print("  AVISO " + m)


print("=" * 78)
print("1. ESTRUTURA DOS 4 TICKETS")
print("=" * 78)
for t in range(1, 5):
    pastas = [d for d in os.listdir(REPO) if d.startswith("ticket-0%d" % t)]
    if not pastas:
        falha("ticket-0%d sem pasta" % t)
        continue
    p = os.path.join(REPO, pastas[0])
    rd = os.path.join(p, "README.md")
    if os.path.exists(rd):
        n = len(open(rd, encoding="utf-8").read())
        ok("%s tem README (%d chars)" % (pastas[0][:28], n))
    else:
        falha("%s sem README" % pastas[0])

print()
print("=" * 78)
print("2. LINKS RELATIVOS EM TODOS OS READMEs")
print("=" * 78)
quebrados = 0
for raiz, _, arquivos in os.walk(REPO):
    if "/.git" in raiz:
        continue
    for a in arquivos:
        if not a.lower().endswith((".md",)):
            continue
        caminho = os.path.join(raiz, a)
        txt = open(caminho, encoding="utf-8").read()
        for texto, alvo in re.findall(r"\[([^\]]+)\]\((?!http|#|mailto)([^)]+)\)", txt):
            limpo = alvo.split("#")[0].strip()
            if not limpo:
                continue
            destino = os.path.normpath(os.path.join(raiz, limpo))
            if not os.path.exists(destino):
                falha("%s: [%s](%s)" % (os.path.relpath(caminho, REPO), texto[:26], alvo))
                quebrados += 1
if quebrados == 0:
    ok("todos os links relativos resolvem")

print()
print("=" * 78)
print("3. TESTES DO T03")
print("=" * 78)
T = os.path.join(REPO, "ticket-03-inventario-de-vm")
if os.path.isdir(T):
    # EXCLUIR este proprio arquivo: ele roda tests/test_*.py, e se incluir a si
    # mesmo entra em recursao (cada chamada abre outra) ate estourar o timeout.
    _eu = os.path.basename(__file__)
    testes = sorted(f for f in os.listdir(os.path.join(T, "tests"))
                    if f.startswith("test_") and f != _eu)
    for t in testes:
        r = subprocess.run([sys.executable, os.path.join(T, "tests", t)],
                           capture_output=True, text=True, timeout=180)
        if r.returncode == 0:
            ok(t)
        else:
            falha("%s (exit %d)" % (t, r.returncode))
    # a auditoria separada
    # executado de tests/, como o CI faz (working-directory do ticket)
    r = subprocess.run([sys.executable, "tests/auditar_vaia3.py"],
                       cwd=T, capture_output=True, text=True, timeout=180)
    if r.returncode == 0:
        ok("auditar_vaia3.py")
    else:
        falha("auditar_vaia3.py")
else:
    falha("pasta do T03 ausente")

print()
print("=" * 78)
print("4. CONTRATO DOS LAUDOS VERSIONADOS")
print("=" * 78)
base = os.path.join(T, "evidencia")
achados = []
for raiz, _, fs in os.walk(base):
    for f in fs:
        if f.startswith("laudo") and f.endswith(".json"):
            achados.append(os.path.join(raiz, f))
for p in sorted(achados):
    try:
        d = json.load(open(p, encoding="utf-8"))
    except Exception as e:
        falha("%s nao e' JSON: %s" % (os.path.relpath(p, REPO), e))
        continue
    chaves = set(d) - {"_nota"}
    if chaves != {"host", "inventario", "conformidade", "resumo"}:
        falha("%s: chaves %s" % (os.path.basename(p), sorted(chaves)))
        continue
    n = len(d["conformidade"])
    sems = [c["regra"] for c in d["conformidade"]
            if c["veredito"] == "nao_verificado" and not c.get("motivo")]
    if sems and not d.get("_nota"):
        falha("%s: nao_verificado sem motivo: %s" % (os.path.basename(p), sems))
    else:
        ok("%s: %d checks, contrato ok%s" % (os.path.basename(p), n,
                                            " (marcado como anterior)" if sems else ""))

print()
print("=" * 78)
print("5. A DEVOLUTIVA ESTA DOCUMENTADA")
print("=" * 78)
laudo = os.path.join(REPO, "docs", "LAUDO-CORRECAO-VAIA3.md")
if os.path.exists(laudo):
    t = open(laudo, encoding="utf-8").read().lower()
    itens = {
        "falso desvio do ssh": "permitrootlogin" in t,
        "config efetiva": "sshd -t" in t,
        "nao_verificado com motivo": "nao_verificado" in t or "não verificado" in t,
        "servicos.proibidos falso conforme": "proibidos" in t,
        "ntp com fontes": "chronyc" in t,
        "o que o CI pegou": "ci pegou" in t,
    }
    for k, v in itens.items():
        if v:
            ok("laudo documenta: " + k)
        else:
            falha("laudo NAO documenta: " + k)
else:
    falha("docs/LAUDO-CORRECAO-VAIA3.md ausente")

print()
print("=" * 78)
print("RESULTADO: %d falha(s), %d aviso(s)" % (falhas, avisos))
print("ENTREGA", "APTA" if falhas == 0 else "COM PENDENCIA")
print("=" * 78)
sys.exit(0 if falhas == 0 else 1)

#!/usr/bin/env python3
"""Toda evidencia DECLARADA ATUAL tem que re-interpretar sem divergencia.

Motivo: em 07/12 a pasta `evidencia/docker-real/` se dizia a evidencia do codigo
atual, mas o inventario dela nao tinha os campos que o codigo daquele dia ja
emitia — re-interpretar dava 12 vereditos diferentes. Um laudo de evidencia que
o proprio codigo nao reproduz e' pior que nao ter laudo: a banca re-interpreta e
acha a contradicao.

As pastas historicas (exec1, exec2, linux-real, docker-real, docker-real-root)
sao declaradas no README e ficam de fora: elas provam o CONTRATO, nao o codigo.
Aqui so' entra o que o README chama de evidencia do codigo publicado.
"""
import sys, os, json, importlib.util

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
spec = importlib.util.spec_from_file_location("mv", os.path.join(RAIZ, "metavm.py"))
mv = importlib.util.module_from_spec(spec)
sys.modules["mv"] = mv
spec.loader.exec_module(mv)

# pastas que o README declara como evidencia do codigo ATUAL
ATUAIS = ["parque-1207"]

falhas = []
print("=" * 74)
print("Re-interpretacao da evidencia declarada atual")
print("=" * 74)
for pasta in ATUAIS:
    d = os.path.join(RAIZ, "evidencia", pasta)
    if not os.path.isdir(d):
        print(f"  FALHA  pasta declarada nao existe: {pasta}")
        falhas.append(pasta)
        continue
    jsons = [f for f in os.listdir(d) if f.endswith(".json")]
    if not jsons:
        print(f"  FALHA  sem laudo .json em {pasta}")
        falhas.append(pasta)
        continue
    for nome in sorted(jsons):
        laudo = json.load(open(os.path.join(d, nome), encoding="utf-8"))
        inv = laudo.get("inventario")
        if not inv:
            print(f"  FALHA  {pasta}/{nome}: sem inventario para re-interpretar")
            falhas.append(f"{pasta}/{nome}")
            continue
        gravado = {c["regra"]: c["veredito"] for c in laudo.get("conformidade", [])}
        agora = {c["regra"]: c["veredito"] for c in mv.conferir(inv)}
        difs = [(r, gravado.get(r), agora.get(r))
                for r in set(gravado) | set(agora) if gravado.get(r) != agora.get(r)]
        if difs:
            print(f"  FALHA  {pasta}/{nome}: {len(difs)} veredito(s) divergem")
            for r, a, b in difs:
                print(f"           {r}: gravado={a!r} novo={b!r}")
            falhas.append(f"{pasta}/{nome}")
        else:
            print(f"  OK     {pasta}/{nome}: {len(gravado)} regras, 0 divergencia")

print("=" * 74)
print("RESULTADO:", "TODA A EVIDENCIA ATUAL REPRODUZ" if not falhas
      else f"{len(falhas)} FALHA(S): {falhas}")
print("=" * 74)
sys.exit(1 if falhas else 0)

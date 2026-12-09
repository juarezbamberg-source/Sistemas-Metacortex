#!/usr/bin/env python3
"""A baseline vive em baseline.yaml, no formato do enunciado do T03.

O que este teste protege:
1. o baseline.yaml ao lado do metavm.py carrega e transcreve EXATAMENTE as 11
   regras da baseline embutida (valor esperado e severidade, uma a uma);
2. o YAML e' a fonte: mudar o esperado no arquivo muda o veredito;
3. os caminhos de erro falam o que houve, sem traceback:
   - arquivo inexistente
   - YAML invalido
   - formato errado (sem 'esperado'/'severidade')
   - regra no YAML que o metavm nao sabe conferir
   - regra sem severidade
"""
import sys, os, json, tempfile, importlib.util, subprocess

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
METAVM = os.path.join(RAIZ, "metavm.py")
BASELINE = os.path.join(RAIZ, "baseline.yaml")

spec = importlib.util.spec_from_file_location("mv", METAVM)
mv = importlib.util.module_from_spec(spec)
sys.modules["mv"] = mv
spec.loader.exec_module(mv)

FALHAS = []
def ok(nome, cond, detalhe=""):
    print(f"  {'OK   ' if cond else 'FALHA'} {nome}")
    if detalhe: print(f"        {detalhe}")
    if not cond: FALHAS.append(nome)

print("=" * 74)
print("1. baseline.yaml existe e transcreve a embutida")
print("=" * 74)
ok("baseline.yaml existe ao lado do metavm.py", os.path.exists(BASELINE))

b = mv.baseline_do_yaml(BASELINE)
ok("carrega 11 regras", len(b) == 11, f"carregou {len(b)}")

divergentes = []
for r in sorted(set(b) | set(mv.BASELINE_EMBUTIDA)):
    a, e = b.get(r), mv.BASELINE_EMBUTIDA.get(r)
    if a is None or e is None:
        divergentes.append(r); continue
    if a["esperado"] != e["esperado"]:
        divergentes.append(f"{r} (esperado: yaml={a['esperado']!r} embutida={e['esperado']!r})")
    if a["severidade"] != e["severidade"]:
        divergentes.append(f"{r} (severidade: yaml={a['severidade']} embutida={e['severidade']})")
ok("nenhuma regra diverge da embutida", not divergentes,
   "" if not divergentes else "; ".join(divergentes))

print("=" * 74)
print("2. o YAML manda: mudar o esperado muda o veredito")
print("=" * 74)
INV = {"so": 'ID=ubuntu\nVERSION_ID="24.04"', "kernel": "6.8.0",
       "sshd": "permitrootlogin prohibit-password\n",
       "servicos": "systemd:ausente\nproc:sshd:1",
       "portas": 'State Recv-Q\nLISTEN 0 128 0.0.0.0:22 0.0.0.0:* users:(("sshd"))\n',
       "chaves": "ssh-ed25519 AAAA u@metacortex-platform", "swap": "",
       "ntp_td": "NTPSynchronized=yes"}

def veredito(baseline, regra):
    l = mv.interpretar(INV)
    c = [x for x in mv.conferir(l, baseline) if x["regra"] == regra][0]
    return c["veredito"], c["esperado"]

v, _ = veredito(b, "so.distribuicao")
ok("com o YAML oficial, ubuntu -> conforme", v == "conforme", f"veredito={v}")

# baseline temporaria pedindo debian
linhas = open(BASELINE, encoding="utf-8").read().replace("distribuicao: ubuntu",
                                                         "distribuicao: debian")
with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as f:
    f.write(linhas); tmp = f.name
try:
    b2 = mv.baseline_do_yaml(tmp)
    v2, esp2 = veredito(b2, "so.distribuicao")
    ok("trocando para debian no YAML, ubuntu -> desvio",
       v2 == "desvio" and esp2 == "debian", f"veredito={v2} esperado={esp2}")
finally:
    os.unlink(tmp)

v3, _ = veredito(b, "so.distribuicao")
ok("a baseline embutida segue dizendo ubuntu", v3 == "conforme", f"veredito={v3}")

print("=" * 74)
print("3. os caminhos de erro falam o que houve (sem traceback)")
print("=" * 74)
def erro(nome, caminho_conteudo, trecho):
    if caminho_conteudo is None:
        alvo = "/nao/existe/baseline.yaml"
    else:
        with tempfile.NamedTemporaryFile("w", suffix=".yaml", delete=False, encoding="utf-8") as f:
            f.write(caminho_conteudo); alvo = f.name
    try:
        mv.baseline_do_yaml(alvo)
        ok(nome, False, "nao levantou erro")
    except mv.ErroBaseline as e:
        ok(nome, trecho in str(e), str(e)[:100])
    finally:
        if caminho_conteudo is not None: os.unlink(alvo)

erro("arquivo inexistente", None, "não encontrada")
erro("YAML invalido", "esperado: [\n  isto: nao fecha", "inválida")
erro("sem 'esperado'/'severidade'", "versao: 1\naplica_a: x\n", "sem 'esperado'")
erro("regra desconhecida", """esperado:
  so:
    distribuicao: ubuntu
    regra_que_nao_existe: 1
severidade:
  alto: [so.distribuicao, regra_que_nao_existe]
""", "não sabe conferi-la")
erro("regra sem severidade", """esperado:
  so:
    distribuicao: ubuntu
severidade:
  medio: [outra.regra]
""", "sem severidade")

print("=" * 74)
print("4. o CLI: --baseline apontando para arquivo inexistente sai com 2")
print("=" * 74)
r = subprocess.run([sys.executable, METAVM, "127.0.0.1", "--chave", __file__,
                    "--baseline", "/nao/existe.yaml"],
                   capture_output=True, text=True, timeout=60)
ok("exit 2", r.returncode == 2, f"exit={r.returncode}")
ok("mensagem clara no stderr", "baseline" in r.stderr.lower(), r.stderr.strip()[:100])
ok("sem traceback", "Traceback" not in r.stderr, "")

print("=" * 74)
print("RESULTADO:", "TODOS OS CASOS PASSARAM" if not FALHAS else f"{len(FALHAS)} FALHA(S): {FALHAS}")
print("=" * 74)
sys.exit(1 if FALHAS else 0)

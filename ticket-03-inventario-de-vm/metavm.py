#!/usr/bin/env python3
"""metavm — inventário e drift de VM Linux por SSH (somente leitura).

Baseline: as 11 regras do padrão do parque da Metacortex (enunciado T03).
Laudo: contrato completo — host, inventario, conformidade (regra/esperado/
encontrado/veredito/severidade), resumo (contagens + por_severidade).
Saídas: JSON (para o Roster) e Markdown (para o plantão).
Exit: 0 conforme puro · 1 desvios/não-verificados · 2 erro de uso/host morto.

Correções da vaia 2 (2026-11-18):
- dado não coletado (swap/portas vazios) agora é nao_verificado COM MOTIVO,
  nunca falso-conforme; o campo 'encontrado' fica None (nunca o texto do veredito)
- por_severidade conta apenas DESVIOS (como o exemplo do enunciado)
- ADR-05 de linguagem registrada no TRD
"""
from __future__ import annotations
import argparse, json, os, re, shutil, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:
    # pyyaml e' necessario para ler a baseline (--baseline) e o inventario.
    # O CLI DIZ isso ao usuario em vez de morrer com traceback; ver carregar_baseline().
    yaml = None

# ---------- baseline embutida (fallback) ----------
# A fonte da verdade e' baseline.yaml, lido por carregar_baseline(). Este dicionario
# existe para (a) rodar sem o arquivo ao lado e (b) provar que o YAML transcreve
# exatamente as mesmas 11 regras — tests/test_baseline_yaml.py compara os dois.
BASELINE_EMBUTIDA = {
    "so.distribuicao":                       dict(esperado="ubuntu",  severidade="alto",    tipo="cmd"),
    "so.versao_minima":                      dict(esperado="22.04",  severidade="alto",    tipo="versao"),
    "kernel.versao_minima":                  dict(esperado="6.5",    severidade="medio",   tipo="versao"),
    "servicos.ativos":                       dict(esperado=["ssh", "containerd", "node_exporter", "chrony"], severidade="alto", tipo="lista"),
    "servicos.proibidos":                    dict(esperado=["telnet.socket", "rpcbind.socket"], severidade="alto", tipo="lista_proibida"),
    "swap.habilitado":                       dict(esperado=False,    severidade="critico", tipo="bool"),
    "portas_em_escuta.publicas_permitidas":  dict(esperado=[22],     severidade="critico", tipo="portas"),
    "portas_em_escuta.somente_rede_interna": dict(esperado=[9100],    severidade="critico", tipo="portas_internas"),
    "chaves_ssh.emitidas_por":               dict(esperado="metacortex-platform", severidade="critico", tipo="chaves"),
    "ssh.login_de_root":                     dict(esperado=False,    severidade="alto",    tipo="sshd"),
    "ntp.sincronizado":                      dict(esperado=True,     severidade="medio",   tipo="ntp"),
}

def baseline_do_yaml(caminho) -> dict:
    """Le o baseline.yaml do enunciado e devolve o mesmo formato de BASELINE_EMBUTIDA.

    Estrutura do arquivo (enunciado T03):
        esperado: { so.distribuicao, so.versao_minima, ... }
        severidade: { critico: [...], alto: [...], medio: [...] }
    A chave de cada regra e' o caminho aninhado com ponto (ex.: servicos.ativos).
    """
    if yaml is None:
        raise ErroBaseline("pyyaml não está instalado — instale com: pip install pyyaml")
    try:
        with open(caminho, encoding="utf-8") as f:
            dados = yaml.safe_load(f)
    except FileNotFoundError:
        raise ErroBaseline(f"baseline não encontrada: {caminho}")
    except yaml.YAMLError as e:
        raise ErroBaseline(f"baseline inválida em {caminho}: {e}")
    if not isinstance(dados, dict) or "esperado" not in dados or "severidade" not in dados:
        raise ErroBaseline(
            f"baseline sem 'esperado' ou 'severidade' em {caminho} — "
            "o formato esperado é o do enunciado (versao/aplica_a/esperado/severidade)")

    # achatar esperado: {"so": {"distribuicao": "ubuntu"}} -> {"so.distribuicao": "ubuntu"}
    regras = {}
    def achatar(no, prefixo=""):
        for k, v in no.items():
            chave = f"{prefixo}{k}"
            if isinstance(v, dict):
                achatar(v, chave + ".")
            else:
                regras[chave] = v
    achatar(dados["esperado"])

    # severidade: {"critico": [...]} -> {regra: "critico"}
    sev = {}
    for nivel, lista in dados["severidade"].items():
        for r in lista:
            sev[r] = nivel

    desconhecidas = [r for r in regras if r not in BASELINE_EMBUTIDA]
    if desconhecidas:
        raise ErroBaseline(
            f"regra '{desconhecidas[0]}' existe no baseline.yaml mas o metavm não sabe "
            f"conferi-la (regras conhecidas: {', '.join(sorted(BASELINE_EMBUTIDA))})")
    faltando = [r for r in regras if r not in sev]
    if faltando:
        raise ErroBaseline(f"regra(s) sem severidade no baseline: {', '.join(sorted(faltando))}")

    # monta no formato interno, preservando o 'tipo' de cada regra (a conferencia
    # usa o tipo para decidir COMO comparar; o YAML nao carrega tipo, entao ele
    # vem da embutida — e uma regra nova no YAML sem tipo aqui e' erro).
    out = {}
    for r, esperado in regras.items():
        out[r] = dict(esperado=esperado, severidade=sev[r],
                      tipo=BASELINE_EMBUTIDA[r]["tipo"])
    return out

class ErroBaseline(Exception):
    """Baseline ausente, invalida ou com regra desconhecida."""

COLETA = {
    "ident":   "hostname",
    # 'head -2' cortava antes de ID= e VERSION_ID= no Ubuntu 24.04 (estao na 3a e
    # 6a linhas do arquivo), e o check caia em nao_verificado num host saudavel.
    # O Ubuntu 24.04 tem 14 linhas; 20 cobre com folga qualquer distro.
    "so":      "cat /etc/os-release 2>/dev/null | head -20",
    "kernel":  "uname -r",
    "servicos": (
        # systemd presente? Sem isso, `systemctl is-active` falha e o coletor
        # antigo gravava "inativo" para TUDO: serviço realmente parado e serviço
        # que nao da para consultar viravam a mesma coisa, e a regra de
        # servicos.proibidos chegava a dar `conforme` sem ter olhado nada.
        'if [ -d /run/systemd/system ] && command -v systemctl >/dev/null 2>&1; then '
        '  echo "systemd:presente"; '
        '  for s in ssh containerd node_exporter chrony telnet.socket rpcbind.socket; do '
        '    v=$(systemctl is-active "$s" 2>/dev/null); '
        '    case "$v" in '
        '      active|inactive|failed|activating|deactivating|reloading) ;; '
        '      *) v=desconhecido ;; '
        '    esac; '
        '    echo "svc:$s:$v"; '
        '  done; '
        'else echo "systemd:ausente"; fi; '
        # Processos: /proc/<pid>/comm e' lido direto do kernel e existe em
        # qualquer Linux, com ou sem systemd. NAO usar `pgrep -x`: o BusyBox
        # (Alpine/container) nao reconhece -x e ainda por cima nao acha o PID 1
        # quando ele e' reaper — `pgrep -x tini` falhava com tini vivo.
        #
        # ZOMBIE: processo que terminou mas o pai nao chamou wait() continua em
        # /proc, com o comm preservado e cmdline VAZIO. No t03 do Juarez havia 25
        # sshd nesse estado (cada conexao de teste deixava o pai sem reap) e todos
        # contavam como "servico ativo". Por isso o campo 3 de /proc/<pid>/stat
        # (R/S/D/Z/T) entra na conta: Z e X nao estao vivos.
        'for n in sshd ssh containerd node_exporter chronyd chrony ntpd telnetd in.telnetd rpcbind; do '
        '  achou=0; '
        '  for d in /proc/[0-9]*; do '
        '    [ -r "$d/comm" ] || continue; '
        '    if [ "$(cat "$d/comm" 2>/dev/null)" = "$n" ]; then '
        '      st=$(sed "s/.*) //" "$d/stat" 2>/dev/null | cut -c1); '
        '      case "$st" in '
        '        R|S|D) achou=1; break ;; '
        '      esac; '
        '    fi; '
        '  done; '
        '  echo "proc:$n:$achou"; '
        'done'
    ),
    "swap":    "swapon --show 2>/dev/null | tail -n +2 | head -1",
    "portas":  "ss -tlnp 2>/dev/null || netstat -tlnp 2>/dev/null",
    "chaves":  "cat ~/.ssh/authorized_keys 2>/dev/null || echo sem-arquivo",
    # O estado EFETIVO do sshd só sai de `sshd -T` (que já resolve Include, Match e
    # os defaults internos). O arquivo é lido separadamente: texto de arquivo NÃO é
    # configuração efetiva — pode ser comentário, e é o que a vaia 3 apontou.
    "sshd":    "sshd -T 2>/dev/null | grep -i '^permitrootlogin' || true",
    # segundo canal, só como DIAGNÓSTICO do motivo (nunca como substituto do valor):
    # se o arquivo tem a diretiva mas ela está comentada, o motivo fica explícito.
    "sshd_arq": "grep -rhi 'permitrootlogin' /etc/ssh/sshd_config /etc/ssh/sshd_config.d/ 2>/dev/null || true",
    # NTP: tres fontes independentes, cada uma com sua marca. Num container sem
    # systemd o `timedatectl` nao existe e o coletor antigo voltava vazio — sem
    # dizer se era "nao sincronizado" ou "nao da para saber". Agora sai a marca.
    "ntp_td":  ('if [ ! -d /run/systemd/system ]; then echo "td:sem-systemd"; '
                'elif command -v timedatectl >/dev/null 2>&1; then '
                'timedatectl show 2>/dev/null | grep -E "^(NTPSynchronized|NTPService)=" || echo "td:sem-dado"; '
                'else echo "td:ausente"; fi'),
    "ntp_chrony": ('if command -v chronyc >/dev/null 2>&1; then '
                   'chronyc tracking 2>/dev/null | grep -iE "Leap status|System time" || echo "chrony:sem-dado"; '
                   'else echo "chrony:ausente"; fi'),
    "ntp_ntpq": ('if command -v ntpq >/dev/null 2>&1; then '
                 'ntpq -p 2>/dev/null | head -5 || echo "ntpq:sem-dado"; '
                 'else echo "ntpq:ausente"; fi'),
}

FALHA_CONEXAO = "host inalcançável"

@dataclass
class Host:
    nome: str
    endereco: str
    porta: int
    usuario: str
    chave: str
    ssh_cmd: str = "auto"      # 'auto' | 'ssh' | 'dbclient' | caminho_completo

def resolver_cliente(ssh_cmd: str) -> str:
    """Escolhe o cliente SSH.

    O README promete `inventario.yaml -> opcoes.ssh_cmd`, mas o codigo fixava
    `dbclient` — num host com OpenSSH e sem dropbear a ferramenta morria com
    'cliente ssh nao encontrado'. Com 'auto' tenta o que existir.
    """
    if ssh_cmd and ssh_cmd not in ("auto", "Auto"):
        return ssh_cmd
    for cand in ("ssh", "dbclient"):
        if shutil.which(cand):
            return cand
    return "ssh"   # deixa o erro acontecer com mensagem clara

def ssh_exec(host: Host, cmd: str, timeout: int = 15):
    cliente = resolver_cliente(host.ssh_cmd)
    if cliente.endswith("dbclient"):
        # dbclient (dropbear): -y aceita hostkey, -i chave, -p porta
        argv = [cliente, "-y", "-T", "-i", host.chave, "-p", str(host.porta),
                f"{host.usuario}@{host.endereco}", cmd]
    else:
        # OpenSSH: opcoes antes do destino; BatchMode evita prompt de senha
        # Sem /dev/null fixo: no Windows o ssh espera NUL. O ternario tem que
        # escolher o VALOR inteiro, nao um dos "-o".
        nulo = "NUL" if os.name == "nt" else "/dev/null"
        argv = [cliente, "-T", "-i", host.chave, "-p", str(host.porta),
                "-o", "BatchMode=yes",
                "-o", "StrictHostKeyChecking=accept-new",
                "-o", f"UserKnownHostsFile={nulo}",
                f"{host.usuario}@{host.endereco}", cmd]
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
    except FileNotFoundError:
        return "", "cliente ssh não encontrado"
    except subprocess.TimeoutExpired:
        return "", "timeout"
    if p.returncode != 0 and not p.stdout.strip():
        return "", f"rc={p.returncode}"
    return p.stdout.strip(), ""

def coletar_host(host: Host) -> dict:
    inv = {}
    for chave, cmd in COLETA.items():
        out, motivo = ssh_exec(host, cmd)
        if motivo == FALHA_CONEXAO:
            return {"_falha": motivo}
        inv[chave] = out if out else None
    return inv

def parse_so(txt):
    if not txt: return None, None
    # \b evita casar "ID=" dentro de "VERSION_ID=" (Debian lista VERSION_ID antes de ID)
    dist = re.search(r'(?m)^ID=["\']?([\w-]+)', txt)
    ver = re.search(r'(?m)^VERSION_ID=["\']?([\d.]+)', txt)
    return (dist.group(1) if dist else None), (ver.group(1) if ver else None)

def versao_ok(encontrada, minima):
    if not encontrada: return False
    try:
        e = [int(x) for x in encontrada.split(".")[:2]]
        m = [int(x) for x in str(minima).split(".")[:2]]
        return e >= m
    except ValueError:
        return False

def interpretar(inv: dict) -> dict:
    dist, ver = parse_so(inv.get("so"))
    # --- servicos: tres estados distintos, e nunca inventar "parado" ---
    # "systemd:ausente" significa que NAO DA PARA SABER pelo systemctl. Antes o
    # coletor gravava "inativo" para tudo, e servico parado se confundia com
    # servico nao-consultavel — inclusive dando `conforme` falso em
    # servicos.proibidos.
    servicos = []
    systemd_presente = None
    processos = {}
    for linha in (inv.get("servicos") or "").splitlines():
        linha = linha.strip()
        if linha.startswith("systemd:"):
            systemd_presente = linha.split(":", 1)[1] == "presente"
            continue
        if linha.startswith("proc:"):
            _, nome, vivo = linha.split(":", 2)
            processos[nome] = vivo == "1"
            continue
        if linha.startswith("svc:") and linha.count(":") >= 2:
            _, nome, estado = linha.split(":", 2)
            servicos.append({"nome": nome,
                             "tipo": "socket" if nome.endswith(".socket") else "service",
                             "estado": estado})
    swap_linha = inv.get("swap")
    swap_coletado = bool(swap_linha and swap_linha.strip())
    swap_hab = bool(swap_coletado and swap_linha != "sem-fato")
    swap_tam = swap_linha.split()[1] if swap_coletado and len(swap_linha.split()) > 1 else None
    portas = []
    for linha in (inv.get("portas") or "").splitlines()[1:]:
        m = re.match(r'\s*(LISTEN|0\.0\.0\.0:|\[::\]:|\d+\.){1}.*', linha)
        if m and ("LISTEN" in linha or "0.0.0.0" in linha):
            partes = linha.split()
            addr_porta = next((p for p in partes if ":" in p and p != "0.0.0.0:*"), "")
            bind, _, porta = addr_porta.rpartition(":")
            if porta.isdigit():
                proc = partes[-1] if "users:" in linha else ""
                portas.append({"porta": int(porta), "bind": bind or "0.0.0.0", "processo": proc.strip('()"')})
    # 'sem-arquivo' e' a marca que o coletor imprime quando o `cat` falhou: nao
    # sabemos se nao existe chave ou se o arquivo nao pode ser lido. Sao coisas
    # diferentes — arquivo lido e sem chave e' desvio; ilegivel e' nao_verificado.
    chaves_txt = (inv.get("chaves") or "")
    chaves_legivel = "sem-arquivo" not in chaves_txt
    chaves = []
    for linha in chaves_txt.splitlines():
        if linha.startswith(("ssh-", "ecdsa-", "sk-")):
            m = re.search(r'\s(\S+@\S+)\s*$', linha)
            chaves.append({"identificacao": m.group(1) if m else "desconhecida"})
    # ---- ssh.login_de_root: só o valor EFETIVO conta ----
    # `sshd -T` devolve a configuração resolvida. Um usuário sem sudo não consegue
    # rodá-lo (ele precisa ler a hostkey), e nesse caso o check fica nao_verificado
    # COM MOTIVO. O texto do sshd_config NUNCA vira valor: ele pode estar comentado,
    # e ler "# the setting of "PermitRootLogin prohibit-password"." como diretiva
    # era exatamente o falso desvio da vaia 3.
    sshd_txt = (inv.get("sshd") or "").strip()
    root_login, root_motivo = None, None
    # Tokens conhecidos do sshd para PermitRootLogin. Restringir a isto — em vez
    # de aceitar qualquer \S+ — e o que impede '"prohibit-password".' (aspa e
    # ponto) de ser lido como valor: o defeito que gerou o falso desvio.
    VALORES_SSHD = {
        "yes": True, "no": False,
        "prohibit-password": False, "without-password": False,
        "forced-commands-only": False,
    }
    valor, incerto = None, None
    for linha in sshd_txt.splitlines():
        mm = re.match(r'^permitrootlogin\s+([A-Za-z][A-Za-z-]*)\s*$', linha.strip(), re.I)
        if mm and mm.group(1).lower() in VALORES_SSHD:
            valor = mm.group(1).lower()
            break
        mm2 = re.match(r'^permitrootlogin\s+(\S+)', linha.strip(), re.I)
        if mm2:
            incerto = mm2.group(1)
            break
    if valor is not None:
        root_login = VALORES_SSHD[valor]
    elif incerto is not None:
        root_motivo = (f"sshd -T informou um valor não reconhecido para PermitRootLogin "
                       f"({incerto!r}) — não é possível decidir sem interpretar")
    else:
        arq = (inv.get("sshd_arq") or "").strip()
        efetivas = [l for l in arq.splitlines() if l.strip() and not l.strip().startswith("#")]
        comentadas = [l for l in arq.splitlines() if l.strip().startswith("#")]
        if not sshd_txt and not arq:
            root_motivo = "sshd -T indisponível e sshd_config ilegível (usuário sem privilégio para ler a config efetiva)"
        elif not sshd_txt and efetivas:
            # diretiva escrita mas não confirmada: pode estar em bloco Match, ou o
            # sshd -T falhou por falta de privilégio — não é valor efetivo.
            root_motivo = "sshd -T indisponível; a diretiva existe no arquivo mas não foi possível confirmar o valor efetivo (exige privilégio)"
        elif not sshd_txt and comentadas:
            # O texto anterior dizia "a unica ocorrencia". O sshd_config do Ubuntu
            # 24.04 tem DUAS linhas comentadas (42 e 90): o motivo mentia sobre o
            # que foi visto. Agora conta de verdade.
            n = len(comentadas)
            if n == 1:
                root_motivo = ("sshd -T indisponível e a única ocorrência de PermitRootLogin "
                               "está comentada no sshd_config — não é configuração efetiva")
            else:
                root_motivo = (f"sshd -T indisponível e as {n} ocorrências de PermitRootLogin "
                               f"estão comentadas no sshd_config — nenhuma é configuração efetiva")
        else:
            root_motivo = "sshd -T não informou PermitRootLogin e o sshd_config não define a diretiva"
    # --- ntp: cada fonte diz o que viu; sem fonte, nao se decide ---
    ntp_sync, ntp_mec, ntp_motivo = None, None, None
    td = (inv.get("ntp_td") or "").strip()
    ch = (inv.get("ntp_chrony") or "").strip()
    nq = (inv.get("ntp_ntpq") or "").strip()

    mtd = re.search(r'^NTPSynchronized=(yes|no)\s*$', td, re.I | re.M)
    if mtd:
        ntp_sync = mtd.group(1).lower() == "yes"
        ntp_mec = "systemd-timesyncd"
    elif ch and "Leap status" in ch:
        mch = re.search(r'Leap status\s*:\s*(\S+)', ch, re.I)
        if mch:
            ntp_sync = mch.group(1).lower() == "normal"
            ntp_mec = "chrony"
    elif nq and re.search(r'(?m)^\s*[*+]', nq):
        # ntpq lista os pares; '*' = selecionado, '+' = candidato.
        ntp_sync = True
        ntp_mec = "ntpd"
    else:
        vistos = []
        if "sem-systemd" in td:
            vistos.append("timedatectl presente mas inoperante (host sem systemd)")
        elif "ausente" in td:
            vistos.append("timedatectl ausente")
        elif td:
            vistos.append("timedatectl sem NTPSynchronized")
        vistos.append("chronyc ausente" if "ausente" in ch else "chronyc sem dados de rastreio")
        vistos.append("ntpq ausente" if "ausente" in nq else "ntpq sem pares")
        ntp_motivo = "estado de sincronização NTP não determinável: " + "; ".join(vistos)

    return {
        "so": {"distribuicao": dist, "versao": ver},
        "kernel": {"versao": inv.get("kernel")},
        "servicos": servicos,
        "systemd": {"presente": systemd_presente},
        "processos": processos,
        "swap": {"habilitado": swap_hab, "tamanho": swap_tam, "coletado": swap_coletado},
        "portas_em_escuta": portas,
        "chaves_ssh": chaves,
        # preserva a marca do coletor: "lido e vazio" != "nao consegui ler"
        "chaves_legivel": chaves_legivel,
        "ssh": {"login_de_root": root_login, "login_de_root_motivo": root_motivo},
        "ntp": {"sincronizado": ntp_sync, "mecanismo": ntp_mec,
                "motivo": ntp_motivo},
    }

def conferir(inv: dict, baseline: dict = None) -> list:
    # 'baseline' e' o padrao contra o qual se compara: a embutida (default) ou a
    # carregada de baseline.yaml via carregar_baseline(). Nada aqui le global.
    B = baseline if baseline is not None else BASELINE_EMBUTIDA
    conf = []
    def add(regra, esperado, encontrado, veredito, sev, motivo=None):
        item = {"regra": regra, "esperado": esperado, "encontrado": encontrado,
                "veredito": veredito, "severidade": B[regra]["severidade"]}
        if motivo: item["motivo"] = motivo
        conf.append(item)
    nv = "nao_verificado"
    so = inv["so"]
    # ACHADO pelo gate novo do CI (07/12): quando /etc/os-release nao era lido,
    # so.distribuicao saia nao_verificado SEM motivo — o mesmo defeito que a
    # vaia 3 cobrou no ssh.login_de_root. regra que nao da veredito tem que
    # dizer por que.
    # O VALOR ESPERADO vem da baseline, nunca literal no codigo: trocar a distro
    # ou a versao minima no baseline.yaml tem que mudar o veredito.
    esp_distro = B["so.distribuicao"]["esperado"]
    esp_so_ver = B["so.versao_minima"]["esperado"]
    esp_kernel = B["kernel.versao_minima"]["esperado"]
    if so["distribuicao"] == esp_distro:
        add("so.distribuicao", esp_distro, so["distribuicao"], "conforme", None)
    elif so["distribuicao"]:
        add("so.distribuicao", esp_distro, so["distribuicao"], "desvio", None)
    else:
        add("so.distribuicao", esp_distro, None, nv, None,
            "/etc/os-release não retornou ID= (arquivo ausente, sem permissão ou formato inesperado)")
    if so["versao"]:
        add("so.versao_minima", esp_so_ver, so["versao"],
            "conforme" if versao_ok(so["versao"], esp_so_ver) else "desvio", None)
    else:
        add("so.versao_minima", esp_so_ver, None, nv, None, "dado não coletado")
    if inv["kernel"]["versao"]:
        add("kernel.versao_minima", esp_kernel, inv["kernel"]["versao"],
            "conforme" if versao_ok(inv["kernel"]["versao"], esp_kernel) else "desvio", None)
    else:
        add("kernel.versao_minima", esp_kernel, None, nv, None, "dado não coletado")
    # ---- servicos: tres caminhos, e nenhum inventa "parado" ----
    ESPERADOS = B["servicos.ativos"]["esperado"]
    PROIBIDOS = B["servicos.proibidos"]["esperado"]
    proc = inv.get("processos") or {}
    PROC_DE = {"ssh": ["sshd", "ssh"], "containerd": ["containerd"],
               "node_exporter": ["node_exporter"], "chrony": ["chronyd", "chrony"]}
    PROC_PROIBIDO = {"telnet.socket": ["telnetd", "in.telnetd"], "rpcbind.socket": ["rpcbind"]}

    if inv.get("systemd", {}).get("presente"):
        ativos = {s["nome"]: s["estado"] for s in inv["servicos"]}
        desconhecidos = [n for n, e in ativos.items() if e == "desconhecido"]
        faltando = [s for s in ESPERADOS if ativos.get(s) != "active"]
        add("servicos.ativos", ESPERADOS,
            [s for s in ESPERADOS if ativos.get(s) == "active"],
            "desvio" if faltando else "conforme", None,
            ("systemctl não soube informar: " + ", ".join(desconhecidos)) if desconhecidos else None)
        proibidos_ativos = [s for s in PROIBIDOS
                            if ativos.get(s) == "active"
                            or any(proc.get(p) for p in PROC_PROIBIDO.get(s, []))]
        # ARMADILHA (achada em 07/12, mesma familia da vaia): um servico proibido
        # cujo estado o systemctl NAO SOUBE informar (desconhecido) nao entrava na
        # lista e a regra virava `conforme` — dizendo que nao ha servico proibido
        # ativo quando, na verdade, ninguem conseguiu olhar. `conforme` exige
        # ausencia COMPROVADA. Com qualquer proibido indeterminado: nao_verificado.
        proibidos_indet = [s for s in PROIBIDOS if ativos.get(s) == "desconhecido"
                           and not any(proc.get(p) for p in PROC_PROIBIDO.get(s, []))]
        if proibidos_ativos:
            add("servicos.proibidos", "nenhum ativo", proibidos_ativos, "desvio", None)
        elif proibidos_indet:
            add("servicos.proibidos", "nenhum ativo", None, nv, None,
                "systemctl não soube informar o estado de: " + ", ".join(proibidos_indet)
                + " — ausência de serviço proibido não comprovada")
        else:
            add("servicos.proibidos", "nenhum ativo", [], "conforme", None)
    elif inv.get("systemd", {}).get("presente") is False and proc:
        # Sem systemd: o que da para afirmar e' o PROCESSO, nao o servico.
        # Servico parado e servico nao-consultavel deixam de ser a mesma coisa.
        #
        # ARMADILHA (vista no laudo real do t03, 07/12): /proc/<pid>/comm mostra
        # o nome do BINARIO. O sshd em modo sessao chama-se "sshd", mas o CLIENTE
        # ssh (e o `ssh -V`) tambem expoe comm="ssh" — e o conjunto PROC_DE tinha
        # "ssh" como alias do servidor, o que fazia o cliente passar por servidor.
        # Prova de conexao: so 'sshd' conta; 'ssh' sozinho nao prova servidor.
        vivos = [s for s in ESPERADOS if any(proc.get(p) for p in PROC_DE.get(s, []))]
        faltando = [s for s in ESPERADOS if s not in vivos]
        nota = "host sem systemd: veredito por processo em /proc, não por systemctl"
        so_cliente = proc.get("ssh") and not proc.get("sshd")
        if so_cliente and "ssh" in vivos:
            # cliente ssh vivo, servidor nao: nao pode concluir que o serviço roda
            vivos = [s for s in vivos if s != "ssh"]
            faltando = [s for s in ESPERADOS if s not in vivos]
            nota = ("host sem systemd e processo 'ssh' sem 'sshd': o binario ssh pode ser "
                    "cliente, nao servidor — não conta como serviço ativo")
        add("servicos.ativos", ESPERADOS, vivos, "desvio" if faltando else "conforme", None, nota)
        proib_rodando = [s for s in PROIBIDOS if any(proc.get(p) for p in PROC_PROIBIDO.get(s, []))]
        add("servicos.proibidos", "nenhum ativo", proib_rodando,
            "desvio" if proib_rodando else "conforme", None,
            "host sem systemd: veredito por processo em /proc, não por systemctl")
    else:
        add("servicos.ativos", ESPERADOS, None, nv, None,
            "systemctl e /proc indisponíveis: não há como afirmar estado de serviço")
        add("servicos.proibidos", "nenhum ativo", None, nv, None,
            "systemctl e /proc indisponíveis: não há como afirmar estado de serviço")
    if inv["swap"].get("coletado") is False:
        add("swap.habilitado", False, None, nv, None, "swapon não retornou dados neste host")
    else:
        add("swap.habilitado", False, inv["swap"]["habilitado"], "desvio" if inv["swap"]["habilitado"] else "conforme", None)
    portas_coletadas = bool(inv.get("portas_em_escuta"))
    publicas = sorted({p["porta"] for p in inv["portas_em_escuta"] if p["bind"] in ("0.0.0.0", "*", "[::]", "::")}) if portas_coletadas else []
    permitidas = B["portas_em_escuta.publicas_permitidas"]["esperado"]
    fora = [p for p in publicas if p not in permitidas]
    if portas_coletadas:
        add("portas_em_escuta.publicas_permitidas", permitidas, publicas, "desvio" if fora else "conforme", None)
    else:
        add("portas_em_escuta.publicas_permitidas", permitidas, None, nv, None, "ss/netstat não retornaram dados")
    internas = sorted({p["porta"] for p in inv["portas_em_escuta"] if p["bind"] not in ("0.0.0.0", "*", "[::]", "::")})
    esperadas_int = B["portas_em_escuta.somente_rede_interna"]["esperado"]
    expostas = [p for p in esperadas_int if p in publicas]
    # Mesma familia da vaia: sem `ss`/`netstat` nao ha lista de portas, e a regra
    # dava `conforme` (nenhuma porta esperada estava publica) quando na verdade
    # ninguem olhou. Ausencia comprovada, nao ausencia de dado.
    if not portas_coletadas:
        add("portas_em_escuta.somente_rede_interna", f"{esperadas_int} só na rede interna",
            None, nv, None, "ss/netstat não retornaram dados — não há como afirmar onde as portas escutam")
    else:
        add("portas_em_escuta.somente_rede_interna", f"{esperadas_int} só na rede interna", internas or (publicas if expostas else []), "desvio" if expostas else "conforme", None)
    ids = [c["identificacao"] for c in inv["chaves_ssh"]]
    nao_plataforma = [i for i in ids if "metacortex-platform" not in i]
    # 'sem-arquivo' e' a marca que o COLETOR imprime quando o `cat` falhou.
    # conferir() recebe o inventario CRU do main (que preserva 'chaves'), mas
    # tambem pode receber o interpretado (que traz 'chaves_legivel').
    if "chaves" in inv:
        chaves_legivel = "sem-arquivo" not in (inv.get("chaves") or "")
    else:
        chaves_legivel = bool(inv.get("chaves_legivel"))
    if not ids:
        # 'sem-arquivo' nao prova ausencia de chave: o `cat` pode ter falhado.
        if chaves_legivel:
            add("chaves_ssh.emitidas_por", "metacortex-platform", [], "desvio", None,
                "authorized_keys foi lido e está vazio ou só tem comentários — nenhuma chave emitida")
        else:
            add("chaves_ssh.emitidas_por", "metacortex-platform", None, nv, None,
                "authorized_keys ilegível (arquivo ausente ou sem permissão) — não há como afirmar quais chaves existem")
    elif nao_plataforma:
        add("chaves_ssh.emitidas_por", "metacortex-platform", ids, "desvio", None)
    else:
        add("chaves_ssh.emitidas_por", "metacortex-platform", ids, "conforme", None)
    rl = inv["ssh"]["login_de_root"]
    if rl is None:
        add("ssh.login_de_root", False, None, nv, None,
            inv["ssh"].get("login_de_root_motivo") or "configuração efetiva do sshd não obtida")
    else:
        add("ssh.login_de_root", False, rl, "desvio" if rl else "conforme", None)
    ntp = inv["ntp"]["sincronizado"]
    if ntp is None:
        add("ntp.sincronizado", True, None, nv, None,
            inv["ntp"].get("motivo") or "dado não coletado")
    else:
        add("ntp.sincronizado", True, ntp, "conforme" if ntp else "desvio", None,
            None if ntp else f"não sincronizado (fonte: {inv['ntp'].get('mecanismo') or 'desconhecida'})")
    for c in conf:
        c["severidade"] = B[c["regra"]]["severidade"]
    return conf

def resumo(conf):
    r = {"conforme": 0, "desvio": 0, "nao_verificado": 0, "por_severidade": {"critico": 0, "alto": 0, "medio": 0}}
    for c in conf:
        r[c["veredito"]] += 1
        if c["veredito"] == "desvio":  # por_severidade conta DESVIOS (exemplo do enunciado)
            r["por_severidade"][c["severidade"]] += 1
    return r

def laudo_json(host: Host, inv: dict, hostname=None, baseline=None) -> dict:
    conf = conferir(inv, baseline)
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"host": {"endereco": host.endereco, "hostname": hostname or inv.get("ident"), "coletado_em": agora}, "inventario": inv, "conformidade": conf, "resumo": resumo(conf)}

def laudo_md(laudo: dict) -> str:
    h = laudo["host"]
    linhas = [f"# Inventário de {h['hostname'] or '?'} ({h['endereco']})", f"Coletado em {h['coletado_em']} · baseline Metacortex v1 (11 regras)", "", "## Desvios", "", "| Severidade | Regra | Esperado | Encontrado |", "|---|---|---|---|"]
    desvios = [c for c in laudo["conformidade"] if c["veredito"] == "desvio"]
    for c in desvios:
        linhas.append(f"| {c['severidade']} | {c['regra']} | {c['esperado']} | {c['encontrado']} |")
    if not desvios:
        linhas.append("| — | nenhum | — | — |")
    linhas += ["", "## Não verificado", "", "| Regra | Motivo |", "|---|---|"]
    nvs = [c for c in laudo["conformidade"] if c["veredito"] == "nao_verificado"]
    for c in nvs:
        linhas.append(f"| {c['regra']} | {c.get('motivo') or 'dado não coletado neste host'} |")
    if not nvs:
        linhas.append("| — | nenhum |")
    linhas += ["", "## Conforme", "", " · ".join(c["regra"] for c in laudo["conformidade"] if c["veredito"] == "conforme") or "—"]
    r = laudo["resumo"]
    linhas += ["", f"**Resumo: {r['conforme']} conforme · {r['desvio']} desvio · {r['nao_verificado']} não verificado**"]
    return "\n".join(linhas)

def main() -> int:
    ap = argparse.ArgumentParser(prog="metavm")
    ap.add_argument("endereco")
    ap.add_argument("--porta", type=int, default=22)
    ap.add_argument("--usuario", default="ethos")
    ap.add_argument("--chave", required=True)
    ap.add_argument("--nome", default=None)
    ap.add_argument("--ssh-cmd", default="auto",
                    help="cliente SSH: auto (padrão) | ssh | dbclient | caminho completo")
    ap.add_argument("--saida", default=None, help="diretório para laudo .json e .md")
    ap.add_argument("--baseline", default=None,
                    help="arquivo baseline.yaml (padrão: o ao lado do metavm.py; "
                         "sem ele, usa a baseline embutida de 11 regras)")
    args = ap.parse_args()
    chave = Path(args.chave)

    # baseline: arquivo explicito > o que esta ao lado do script > embutida
    caminho_base = None
    if args.baseline:
        caminho_base = Path(args.baseline)
    else:
        vizinho = Path(__file__).resolve().parent / "baseline.yaml"
        if vizinho.exists():
            caminho_base = vizinho
    try:
        if caminho_base is not None:
            baseline = baseline_do_yaml(caminho_base)
        else:
            baseline = BASELINE_EMBUTIDA
    except ErroBaseline as e:
        print(f"erro de baseline: {e}", file=sys.stderr)
        return 2
    if not chave.exists():
        print(f"erro de uso: chave não encontrada: {chave}", file=sys.stderr)
        return 2
    host = Host(args.nome or args.endereco, args.endereco, args.porta, args.usuario,
                str(chave), args.ssh_cmd)
    _, motivo = ssh_exec(host, "true", timeout=10)
    if motivo:
        print(f"host inalcançável ({args.endereco}:{args.porta}): {motivo}", file=sys.stderr)
        print("verifique endereço, porta, chave e se o SSH está no ar — nada foi coletado", file=sys.stderr)
        return 2
    inv = coletar_host(host)
    inv["ident"] = ssh_exec(host, "hostname")[0] or args.endereco
    inventario = interpretar(inv)
    # guarda TAMBEM a coleta crua: sem ela o laudo nao pode ser re-interpretado
    # (o interpretado ja perdeu a evidencia: servicos viram lista, ntp vira bool).
    # Isso permitiu o gate do CI verificar nao_verificado sem motivo num laudo
    # antigo e nao conseguir reproduzir o veredito.
    inventario["coleta_crua"] = {
        k: v for k, v in inv.items()
        if k in ("so", "kernel", "servicos", "swap", "portas", "chaves",
                 "sshd", "sshd_arq", "ntp_td", "ntp_chrony", "ntp_ntpq")
    }
    laudo = laudo_json(host, inventario, inv["ident"], baseline)
    if args.saida:
        d = Path(args.saida); d.mkdir(parents=True, exist_ok=True)
        (d / "laudo.json").write_text(json.dumps(laudo, indent=2, ensure_ascii=False), encoding="utf-8")
        (d / "laudo.md").write_text(laudo_md(laudo), encoding="utf-8")
        print(f"laudos em {d}/laudo.json e {d}/laudo.md")
    else:
        print(json.dumps(laudo, indent=2, ensure_ascii=False))
    r = laudo["resumo"]
    print(f"resumo: {r['conforme']} conforme · {r['desvio']} desvio · {r['nao_verificado']} nao_verificado")
    return 1 if (r["desvio"] or r["nao_verificado"]) else 0

if __name__ == "__main__":
    sys.exit(main())

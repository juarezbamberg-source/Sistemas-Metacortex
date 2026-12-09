# Ticket 03 — metavm: inventário e drift de VMs por SSH

CLI **somente leitura** que conecta por SSH, coleta fatos da VM, compara com a baseline
e dá veredito por check: `conforme` / `desvio` / `nao_verificado` (sempre com motivo e
severidade). Saída Markdown + JSON; exit 0/1/2.

## A baseline é um arquivo: `baseline.yaml`

O padrão esperado de toda VM do parque vive em **`baseline.yaml`**, no formato do
enunciado (`versao` / `aplica_a` / `esperado` / `severidade`). O `metavm` lê dele o
valor esperado **e** a severidade de cada uma das 11 regras — nada disso está
literal no código.

O `metavm` procura a baseline nesta ordem:

1. o caminho passado em `--baseline`;
2. o `baseline.yaml` na mesma pasta do `metavm.py`;
3. sem nenhum dos dois, a baseline embutida (as mesmas 11 regras, para rodar o
   arquivo sozinho em qualquer máquina).

```bash
python3 metavm.py 10.0.0.12 --chave ~/.ssh/id_ed25519 --baseline baseline.yaml
```

Trocar o esperado no YAML muda o veredito — e é isso que faz dele a fonte da
verdade. `tests/test_baseline_yaml.py` prova a paridade entre o arquivo e a
baseline embutida, que o YAML manda de fato, e que os erros de baseline (arquivo
ausente, YAML inválido, regra desconhecida) saem com mensagem clara e exit 2,
nunca traceback.

## Uso

```bash
python3 metavm.py 10.0.0.12 --chave ~/.ssh/id_ed25519 --usuario ubuntu \
    --porta 22 --ssh-cmd auto --saida laudos/
```

| Argumento | O que é |
|---|---|
| `endereco` | host a auditar (posicional, obrigatório) |
| `--chave` | chave privada SSH (obrigatório) |
| `--porta` | porta SSH (padrão 22) |
| `--usuario` | usuário da conexão (padrão `ethos`) |
| `--ssh-cmd` | `auto` (padrão) · `ssh` · `dbclient` · caminho completo |
| `--saida` | diretório para `laudo.json` e `laudo.md` |
| `--baseline` | caminho do `baseline.yaml` (padrão: o ao lado do `metavm.py`) |
| `--nome` | nome do host no laudo |

Exit codes: **0** tudo conforme · **1** existe desvio ou não verificado · **2** erro de uso
ou host inalcançável (nada é coletado).

## As 11 regras da baseline

| Regra | Esperado | Severidade | Tipo |
|---|---|---|---|
| `so.distribuicao` | `ubuntu` | alto | cmd |
| `so.versao_minima` | `22.04` | alto | versao |
| `kernel.versao_minima` | `6.5` | medio | versao |
| `servicos.ativos` | `ssh` `containerd` `node_exporter` `chrony` | alto | lista |
| `servicos.proibidos` | nenhum ativo (`telnet.socket`, `rpcbind.socket`) | alto | lista |
| `swap.habilitado` | `false` | critico | bool |
| `portas_em_escuta.publicas_permitidas` | `[22]` | critico | portas |
| `portas_em_escuta.somente_rede_interna` | `[9100]` | critico | portas |
| `chaves_ssh.emitidas_por` | `metacortex-platform` | critico | chaves |
| `ssh.login_de_root` | `false` | alto | sshd |
| `ntp.sincronizado` | `true` | medio | ntp |

Baseline **fixa em código** (`BASELINE`, no topo de `metavm.py`) — é a do enunciado, não
configurável.

## O que o metavm faz de diferente

**Nunca inventa estado.** Três decisões que custaram correções e hoje estão travadas por
teste automatizado no CI:

1. **`ssh.login_de_root` usa só a configuração efetiva.** O valor vem de `sshd -T` (que
   resolve `Include`, blocos `Match` e os defaults internos). O texto do `sshd_config` é
   lido por um canal separado e serve **apenas** para redigir o motivo — nunca como valor.
   Sem `sshd -T`, o veredito é `nao_verificado` com o motivo explícito.
2. **Serviço: três estados, não dois.** `active` / `inactive` / `desconhecido`. Sem systemd,
   o veredito é por **processo em `/proc/<pid>/comm`, filtrando o estado** em
   `/proc/<pid>/stat` (só `R`, `S` e `D` estão vivos; `Z` é zumbi e não conta).
3. **NTP com três fontes independentes.** `timedatectl show`, `chronyc tracking` e `ntpq -p`.
   Nenhuma disponível → `nao_verificado` com o motivo nomeando cada fonte.

## Evidência

| Arquivo | O que prova |
|---|---|
| [`evidencia/docker-real/`](evidencia/docker-real/) | Ubuntu 24.04 real em Docker, usuário **sem sudo**: `ssh.login_de_root` sai `nao_verificado` com motivo (antes saía `desvio` — o falso positivo que a banca apontou) |
| [`evidencia/docker-real-root/`](evidencia/docker-real-root/) | **Controle experimental**: mesmo host, mesmo usuário root, só a configuração muda → `desvio` com `PermitRootLogin yes`, `conforme` com a padrão |
| [`evidencia/exec1/`](evidencia/exec1/) · [`exec2/`](evidencia/exec2/) | Duas execuções idênticas (idempotência), contrato do laudo, exit 1 |
| [`evidencia/linux-real/`](evidencia/linux-real/) | Auditoria contra nó Debian 12 de verdade |

O [`evidencia/README.md`](evidencia/README.md) diz qual evidência corresponde a qual versão
do código — as pastas `exec1`, `exec2` e `linux-real` são de novembro e valem como histórico
do contrato; a evidência do código atual é `docker-real/` e `docker-real-root/`.

## Testes

```bash
cd ticket-03-inventario-de-vm
for t in tests/test_*.py; do python3 "$t"; done
```

| Teste | Trava |
|---|---|
| `tests/test_vaia3.py` | comentário do `sshd_config` não vira valor; valor desconhecido não vira veredito |
| `tests/test_servicos_ntp.py` | serviço não-consultável ≠ serviço parado; NTP com 3 fontes |
| `tests/test_zombie.py` | zumbi não conta como serviço; cliente `ssh` ≠ servidor |
| `tests/test_armadilha_ssh.py` | `comm='ssh'` sozinho não vira serviço ativo |
| `tests/test_cliente.py` | opções certas por cliente SSH (`ssh` × `dbclient`) |
| `tests/auditar_vaia3.py` | 18 casos adversariais contra `interpretar()`/`conferir()` |

Rodam no CI a cada push que toque `.py`, junto com o gate de regressão das correções
cobradas pela banca.

## Especificação

| Item | Caminho |
|---|---|
| PRD | [`spec/PRD.md`](spec/PRD.md) |
| TRD + 4 ADRs | [`spec/TRD-ADRs.md`](spec/TRD-ADRs.md) |
| Ciclo OpenSpec versionado | [`openspec/changes/auditoria-vm-ssh/openspec.md`](openspec/changes/auditoria-vm-ssh/openspec.md) |

## Histórico de correções da banca

O laudo completo, com causa, correção e prova de cada devolutiva, está em
[`docs/LAUDO-CORRECAO-VAIA3.md`](../docs/LAUDO-CORRECAO-VAIA3.md). Resumo:

| Devolutiva | O que era | Estado |
|---|---|---|
| Vaia 3 | `ssh -T` falha → caía no `grep` do arquivo e lia um **comentário** como diretiva → falso `desvio` | corrigido, provado em Docker real |
| Anexo | `servicos.proibidos` dava `conforme` **sem ter olhado** (systemctl ausente virava "inativo") | corrigido: veredito por `/proc`, com motivo |
| Anexo | `timedatectl` vazio virava `nao_verificado` genérico | corrigido: motivo nomeia cada fonte |
| Auditoria | `so.distribuicao` saía `nao_verificado` **sem motivo** | corrigido |

## Limitações declaradas

- O parque de teste original eram servidores **dropbear** sobre o mesmo kernel, não VMs
  heterogêneas. As provas em Docker real (07/12) eliminam parte disso.
- `systemctl`, `timedatectl` e `ss` não existem num container sem systemd — nesses casos o
  metavm diz `nao_verificado` com motivo, em vez de inventar veredito.
- O teste de conexão como `root` foi feito em container de laboratório; num host de
  produção a política de acesso a root é outra.

# Vaia 3 — `ssh.login_de_root`: configuração efetiva, não texto de arquivo

**Ticket:** T03 — metavm (inventário e drift de VM por SSH)
**Data:** 2026-12-07
**Devolvida por:** banca do Desafio 03 (pós em Engenharia Cloud com IA)

---

## O apontamento

> "Rodei o metavm.py num Ubuntu 24.04 com um usuário sem sudo e o ssh.login_de_root saiu
> como desvio, porque, quando o sshd -T falha, a coleta cai no grep do /etc/ssh/sshd_config
> com tail -1 e lê o comentário `# the setting of "PermitRootLogin prohibit-password".`
> como se fosse a diretiva. Faça a falta da configuração efetiva resultar em nao_verificado,
> com o motivo, em vez de usar o texto do arquivo como substituto."

Confirmado, e o defeito era **pior** do que o relato: havia dois defeitos empilhados.

---

## 1. A causa

O comando de coleta era:

```sh
sshd -T 2>/dev/null | grep -i permitrootlogin || grep -ri permitrootlogin /etc/ssh/sshd_config /etc/ssh/sshd_config.d/ 2>/dev/null | tail -1
```

**Defeito 1 — o `||` trata arquivo como configuração.**
`sshd -T` precisa ler a hostkey, então falha para um usuário sem privilégio. O `||` então
cai no `grep` do arquivo, e o `tail -1` pega a última ocorrência — que num Ubuntu 24.04 é
um comentário.

**Defeito 2 — o regex capturava lixo.**
`re.search(r'permitrootlogin\s+(\S+)', texto)` sobre a linha comentada devolve
`prohibit-password".` — **com as aspas e o ponto final**, porque `\S+` não respeita
fronteira de palavra. Essa string não está na lista de valores seguros, logo a regra virava
`True` e o veredito saía `desvio`.

Prova com o texto literal do relatório:

```
texto do arquivo : # the setting of "PermitRootLogin prohibit-password".
regex capturou   : 'prohibit-password".'
valor seguro?    : False
root_login       : True    -> veredito desvio
```

### Não era caso de borda

Extraí o `sshd_config` **oficial do pacote** `openssh-server` do Ubuntu 24.04
(`9.9p1-3ubuntu3.2`, de `ports.ubuntu.com`). A **linha 102** é exatamente:

```
# the setting of "PermitRootLogin prohibit-password".
```

E é a **última** ocorrência de `permitrootlogin` no arquivo. Ou seja: **qualquer** usuário
sem sudo, em **qualquer** Ubuntu 24.04 recém-instalado, caía nesse falso desvio.

---

## 2. A correção

**Separação de canais.** A configuração efetiva só pode vir de `sshd -T`, que resolve
`Include`, blocos `Match` e os defaults internos do binário. O arquivo passou a ser lido por
um comando separado, usado **apenas para redigir o motivo** — nunca como valor.

```python
COLETA = {
    # canal 1 — VALOR: só o que o sshd realmente aplica
    "sshd":     "sshd -T 2>/dev/null | grep -i '^permitrootlogin' || true",
    # canal 2 — DIAGNÓSTICO: presença de diretiva vs. comentário
    "sshd_arq": "grep -rhi 'permitrootlogin' /etc/ssh/sshd_config "
                "/etc/ssh/sshd_config.d/ 2>/dev/null || true",
}
```

A âncora `^` impede que a saída do `sshd -T` case em algo que não seja diretiva de primeira
coluna.

**Interpretação:** o valor só existe se a linha começar pela diretiva. Em qualquer outro
caso o resultado é `None`, e `None` vira `nao_verificado` **com motivo**.

**O regex também foi endurecido.** Na auditoria adversarial de 07/12 apareceu um vazamento
que a primeira correção não fechava: `re.match(r'^permitrootlogin\s+(\S+)')` aceitava
`prohibit-password".` — aspa e ponto — e, pior, **qualquer token desconhecido virava "root
liberado"**. Agora o valor é comparado contra a tabela real do sshd:

```python
VALORES_SSHD = {
    "yes": True, "no": False,
    "prohibit-password": False, "without-password": False,
    "forced-commands-only": False,
}
```

Se o `sshd -T` devolver algo que não está nessa lista (`"yes"`, `yes.`, `yesish`), o
resultado é `nao_verificado` com motivo `sshd -T informou um valor não reconhecido para
PermitRootLogin (...)`. **Nunca `desvio`, nunca `conforme`** — porque um valor que não se
entende não autoriza veredito.

**Quatro motivos distintos**, porque dizer *por que* não deu para verificar é metade do
requisito:

| Situação | Motivo registrado |
|---|---|
| `sshd -T` falhou, arquivo ilegível | `sshd -T indisponível e sshd_config ilegível (usuário sem privilégio para ler a config efetiva)` |
| `sshd -T` falhou, diretiva **comentada** | `sshd -T indisponível e a única ocorrência de PermitRootLogin está comentada no sshd_config — não é configuração efetiva` |
| `sshd -T` falhou, diretiva existe no arquivo | `sshd -T indisponível; a diretiva existe no arquivo mas não foi possível confirmar o valor efetivo (exige privilégio)` |
| `sshd -T` respondeu, sem a chave | `sshd -T não informou PermitRootLogin e o sshd_config não define a diretiva` |

Note o terceiro caso: mesmo com a diretiva presente e **não** comentada, o veredito continua
`nao_verificado`. Ela pode estar dentro de um bloco `Match` que não se aplica — o valor
efetivo permanece desconhecido.

**Contrato preservado:** o motivo novo vive em `inventario.ssh.login_de_root_motivo`, que é
dado de coleta. A estrutura de `conformidade` não mudou.

---

## 3. Prova — 8 casos automatizados

`tests/test_vaia3.py`, incluindo o cenário exato da banca:

```
OK   banca: sshd -T falhou + diretiva COMENTADA
      veredito='nao_verificado' | encontrado=None
OK   banca: sshd -T falhou + diretiva efetiva no arquivo (nao confirmada)
      veredito='nao_verificado' | encontrado=None
OK   sem sudo, sem nada legivel
      veredito='nao_verificado' | encontrado=None
OK   sshd -T funcionou: root liberado -> desvio
OK   sshd -T funcionou: prohibit-password -> conforme
OK   sshd -T funcionou: no -> conforme
OK   sshd -T funcionou: yes + arquivo comentado (o -T manda) -> desvio
OK   sshd -T funcionou sem a chave -> nao_verificado
RESULTADO: TODOS OS CASOS PASSARAM
```

---

## 4. PROVA FINAL — Docker real, Ubuntu 24.04, sem sudo

Executado em container `ubuntu:24.04` oficial, em 07/12/2026 13:13 UTC. **Não é simulação:**
OpenSSH instalado pelo `apt`, usuário criado sem grupo sudo, conexão SSH real.

Ambiente confirmado:

```
OpenSSH_9.6p1 Ubuntu-3ubuntu13.20, OpenSSL 3.0.13
uid=1001(ethos) gid=1001(ethos) groups=1001(ethos)
bash: line 1: sudo: command not found        <-- o cenário da banca, confirmado
```

### O check, no laudo real

```json
{
  "regra": "ssh.login_de_root",
  "esperado": false,
  "encontrado": null,
  "veredito": "nao_verificado",
  "severidade": "alto",
  "motivo": "sshd -T indisponível e a única ocorrência de PermitRootLogin está comentada no sshd_config — não é configuração efetiva"
}
```

**Antes da correção: `desvio`. Depois: `nao_verificado`, com motivo.** Era o pedido.

Resumo do laudo: `3 conforme · 4 desvio · 4 nao_verificado`, exit 1. Os 4 desvios são do
container (swap ligado, porta 2222 exposta, sem containerd/node_exporter/chrony, chave sem
identificador `metacortex-platform`) — o metavm está medindo um container, não um host do
parque.

---

## 5. Bug adicional que esta rodada revelou

O laudo trouxe `so.distribuicao: nao_verificado` num Ubuntu 24.04 saudável. Investigando:

```
comando antigo : cat /etc/os-release | head -2
arquivo        : PRETTY_NAME=... / NAME=... / VERSION_ID="24.04" / ... / ID=ubuntu
```

No Ubuntu 24.04 o `VERSION_ID` está na **3ª linha** e o `ID` na **6ª**. Com `head -2` o
parser recebia apenas `PRETTY_NAME` e `NAME`, devolvia `(None, None)` e o check caía em
`nao_verificado` num host perfeito.

**Correção:** `head -20` (o arquivo do Ubuntu tem 14 linhas; 20 cobre com folga as distros
comuns).

```
com head -2  -> (None, None)
com head -20 -> ('ubuntu', '24.04')   -> so.distribuicao: conforme
```

Nenhum laudo anterior pegava isso porque as imagens do parque de teste listavam `ID=` nas
duas primeiras linhas. **Era um `nao_verificado` falso — o mesmo tipo de defeito da vaia 3,
só que em outra regra.**

---

## 6. Bug adicional: cliente SSH fixo contradizia o README

O README, seção *Requisitos*, promete:

> cliente SSH (`dbclient` do dropbear ou OpenSSH) configurável em `inventario.yaml → opcoes.ssh_cmd`

O código tinha o cliente **fixo** em `dbclient`. Num host com OpenSSH e sem dropbear — o
caso do Ubuntu do container — a ferramenta morria com `cliente ssh não encontrado`, sem
como trocar.

**Correção:** `Host.ssh_cmd` (padrão `auto`), `--ssh-cmd` no CLI e `resolver_cliente()`, que
com `auto` usa o primeiro que existir. Cada cliente recebe os argumentos certos:

| Cliente | Argumentos |
|---|---|
| OpenSSH `ssh` | `-T -i CHAVE -p PORTA -o BatchMode=yes -o StrictHostKeyChecking=accept-new -o UserKnownHostsFile=<nulo>` |
| `dbclient` | `-y -T -i CHAVE -p PORTA` |

`<nulo>` é `/dev/null` em Linux e `NUL` no Windows. Um defeito meu nessa escolha —
`/dev/null` **e** `NUL` saíam juntos na mesma linha — foi pego pelo teste e corrigido.

---

## 7. O que não mudou

- As outras 10 regras da baseline não foram tocadas.
- `por_severidade` continua contando **apenas desvios** (correção da vaia 2 preservada).
- O contrato do laudo (`host` / `inventario` / `conformidade` / `resumo`) está idêntico.
- Exit codes preservados: 0 conforme puro · 1 desvio/não verificado · 2 erro de uso/host morto.

---

## 8. O teste como `root` — feito em 07/12/2026, 13:40 UTC

A primeira rodada tinha deixado esta lacuna: o sshd foi iniciado com `PermitRootLogin=no`,
então a conexão como root era recusada. **Agora está fechada.**

É o que mais importa, porque é o **controle experimental**: mesmo comando, mesmo usuário
root, mesmo host — só a configuração do sshd muda.

| Configuração do sshd | `sshd -T` responde | `encontrado` | Veredito |
|---|---|---|---|
| drop-in com `PermitRootLogin yes` | `permitrootlogin yes` | `true` | **desvio** |
| drop-in removido (padrão do Ubuntu) | `permitrootlogin without-password` | `false` | **conforme** |

Conexão comprovada como root: `uid=0(root) gid=0(root) groups=0(root)`.

Laudos versionados em
[`evidencia/docker-real-root/`](../ticket-03-inventario-de-vm/evidencia/docker-real-root/): `laudo-root-liberado.json`,
`laudo-root-padrao.json` e o `RESUMO.txt` com o quadro acima.

### Por que não usei `sshd -p 2223 -o PermitRootLogin=yes`

Porque **não teria provado nada**. `sshd -T` é o sshd *lendo a configuração*: ele não vê as
opções de linha de comando de uma instância que já está rodando. O daemon aceitaria root,
mas o `sshd -T` continuaria respondendo `without-password` — e o laudo sairia `conforme`.

Por isso a diretiva foi escrita num **drop-in de verdade**
(`/etc/ssh/sshd_config.d/99-metavm-root.conf`), que é exatamente o caso "diretiva existe e
não está comentada" — o mesmo cenário do relato da banca, invertido.

### Um defeito do próprio script de teste

`Set-Content` no PowerShell 5.1 converte `\n` em `\r\n`. O bash do container recebeu uma
linha com `\r` e reclamou (`$'\r': command not found`, linha 94). **Não afetou nenhum
resultado** — os dois laudos saíram completos e idênticos ao esperado —, mas a correção é
`[IO.File]::WriteAllText(...)` com `Encoding::ASCII`, que não mexe nos finais de linha.

---

## 9. Limites honestos que restam

- **`ssh.login_de_root` está coberto nos dois sentidos** com execução real como root.
- O motor SSH continua sendo `dbclient`/`ssh` via subprocess; nada de biblioteca externa.
- O `nao_verificado` de `systemctl`, `timedatectl` e `ss` persiste — é característica do
  container, não da ferramenta: sem systemd não há serviço para consultar.
- Os 3 `nao_verificado` que sobram nos dois laudos são os mesmos de antes (serviços sem
  systemd, `timedatectl` ausente, chave sem identificador `metacortex-platform`).

---

## 10. Como reproduzir

O caminho completo (os dois sentidos) está em `teste-root-2223.ps1`, no chat. O essencial:

```bash
# base
docker run -d --name t03 ubuntu:24.04 sleep infinity
docker exec t03 bash -lc "apt-get update -qq; apt-get install -y -qq openssh-server python3"
docker exec t03 bash -lc "useradd -m -s /bin/bash ethos"
docker cp userkey-openssh t03:/root/userkey
docker cp metavm.py t03:/root/metavm.py
docker exec t03 bash -c "ssh-keygen -y -f /root/userkey > /root/userkey.pub; \
    mkdir -p /run/sshd; ssh-keygen -A"

# ---- sentido A: root LIBERADO -> espera desvio ----
docker exec t03 bash -c "printf 'PermitRootLogin yes\n' \
    > /etc/ssh/sshd_config.d/99-teste.conf"
docker exec t03 bash -c "cd /root && ssh-keygen -y -f userkey > /root/.ssh/authorized_keys"
docker exec t03 bash -c "/usr/sbin/sshd -p 2223"
docker exec t03 bash -c "sshd -T | grep -i '^permitrootlogin'"      # permitrootlogin yes
docker exec t03 bash -c "cd /root && python3 metavm.py 127.0.0.1 --porta 2223 \
    --usuario root --chave /root/userkey --ssh-cmd ssh --saida /root/saida-A"

# ---- sentido B: config padrao -> espera conforme ----
docker exec t03 bash -c "rm -f /etc/ssh/sshd_config.d/99-teste.conf"
docker exec t03 bash -c "/usr/sbin/sshd -p 2224"
docker exec t03 bash -c "sshd -T | grep -i '^permitrootlogin'"      # ... without-password
docker exec t03 bash -c "cd /root && python3 metavm.py 127.0.0.1 --porta 2224 \
    --usuario root --chave /root/userkey --ssh-cmd ssh --saida /root/saida-B"
```

Não precisa de `-p` no `docker run`: todo o teste roda **dentro** do container.

Três armadilhas que custaram rodadas e ficam registradas:

1. **`sshd` em container sem systemd** exige `mkdir -p /run/sshd`, senão:
   `Missing privilege separation directory: /run/sshd`. O pacote só cria o diretório via
   `systemd-tmpfiles`, que não roda num container com `sleep infinity`.
2. **Chave gerada por `dropbearkey` não serve para o OpenSSH.**
   `Load key: error in libcrypto` — o formato é binário do dropbear, não
   `-----BEGIN OPENSSH PRIVATE KEY-----`. Tem que ser `ssh-keygen`.
3. **`Set-Content` do PowerShell 5.1 grava CRLF**, e um `.sh` com `\r` morre no bash do
   container (`$'\r': command not found`). Usar `[IO.File]::WriteAllText` com ASCII.

---

*Laudo de correção da vaia 3. Execuções reais, artefatos versionados em
`ticket-03-inventario-de-vm/evidencia/`.*

---

# Anexo — correção de `servicos.*` e `ntp.sincronizado` (07/12/2026)

Pedido: "vamos trabalhar para corrigir systemctl e timedatectl". A investigação
achou **três defeitos**, e o mais grave não era o relatado.

## Defeito 1 — `inativo` inventado (o relatado)

```sh
systemctl is-active $s.service || systemctl is-active $s || echo inativo
```

Num host **sem systemd** (container), os dois `systemctl` falham e o `||` grava
`inativo`. Resultado: **serviço realmente parado** e **serviço que não dá para
consultar** viravam o mesmo texto. O laudo dizia `desvio` em `servicos.ativos`
sem ter olhado nada.

## Defeito 2 — `conforme` falso em `servicos.proibidos` (mais grave)

Consequência direta do anterior: se o systemctl não responde, o coletor grava
`inativo` para `telnet.socket` e `rpcbind.socket`. O check lê "não está ativo" e
responde **`conforme`**.

Num container em que o `telnetd` estava **rodando de verdade**, o metavm antigo
deu `conforme`. Prova:

```
servicos.proibidos
  ANTES: conforme  encontrado=[]        <-- TELNET RODANDO E PASSOU
  AGORA: desvio    encontrado=['telnet.socket']
```

É o pior tipo de erro num inventário de conformidade: **aprovar um host por não
ter conseguido olhar**.

## Defeito 3 — o `||` duplicava linhas

`systemctl is-active` responde `inactive` **e retorna exit 3**. O `||` dispara:

```
ssh:inactive
inactive
inativo
```

Três linhas onde devia haver uma. O parser antigo pegava a primeira, mas o
formato já estava corrompido — e `is-active` de um serviço inexistente responde
`unknown`, que também virava texto solto.

## Defeito 4 — NTP sem saber a origem

```sh
timedatectl ... || timedatectl ... | grep -i sync
```

Sem `timedatectl`, a saída era vazia e o check caía em `nao_verificado` com
motivo genérico `"dado não coletado"` — sem dizer **o que** faltou. E o campo
`mecanismo` era atribuído a `systemd-timesyncd` por adivinhação.

---

## A correção

**Serviços — três caminhos explícitos:**

| Situação | Fonte | Veredito |
|---|---|---|
| systemd presente | `systemctl is-active` | `active`/`inactive` reais; `unknown` → `nao_verificado` naquele serviço |
| systemd ausente, `/proc` legível | `/proc/<pid>/comm` | veredito **por processo**, com motivo declarando o método |
| `systemd:ausente` sem mais nada | — | `nao_verificado` com motivo |

Os estados agora são **três**, não dois: `active`, `inactive` e `desconhecido`.
`desconhecido` nunca conta como ativo nem como parado.

**A verificação por processo usa `/proc/<pid>/comm`, não `pgrep`.** Motivo
concreto: neste container o `pgrep` é **BusyBox**, que não reconhece `-x` e
**não acha o PID 1** — `pgrep -x tini` voltava vazio com o `tini` vivo. Ler
`/proc/*/comm` é do kernel, funciona em qualquer Linux e é imune a esse tipo de
diferença entre implementações.

**Prova de que o detector enxerga processo real** (`work/provar_deteccao_real.py`):

```
ANTES          sshd: 0 | telnetd: 0
DURANTE        sshd: 1 | telnetd: 1     <- dois processos rodando
vereditos      servicos.ativos   desvio  ['ssh']
               servicos.proibidos desvio ['telnet.socket']
DEPOIS         sshd: 0 | telnetd: 0     <- processos encerrados
```

**NTP — três fontes independentes:**

| Fonte | Como lê | `mecanismo` |
|---|---|---|
| `timedatectl show` | `NTPSynchronized=yes/no` | `systemd-timesyncd` |
| `chronyc tracking` | `Leap status: Normal` | `chrony` |
| `ntpq -p` | linha com `*` ou `+` | `ntpd` |

Nenhuma disponível → `nao_verificado` com motivo que **nomeia cada fonte** e diz
o que aconteceu com ela:

```
estado de sincronização NTP não determinável: timedatectl ausente (host sem
systemd); chronyc ausente; ntpq ausente
```

## Prova no ambiente real

Executado neste sandbox, que é um container **sem systemd** — o mesmo caso do
container do Juarez. O `COLETA` do arquivo publicado foi executado de verdade,
via subprocess, e o resultado passou pelo interpretador:

```
--- servicos (exit 0) ---
systemd:ausente
proc:sshd:0
proc:ssh:0
...

servicos.ativos      desvio          encontrado=[]
                     motivo=host sem systemd: veredito por processo em /proc, não por systemctl
servicos.proibidos   conforme        encontrado=[]
                     motivo=host sem systemd: veredito por processo em /proc, não por systemctl
ntp.sincronizado     nao_verificado  encontrado=None
                     motivo=estado de sincronização NTP não determinável: timedatectl ausente ...
```

Aqui não há `sshd` rodando, então `servicos.ativos: desvio` **está correto** — é
um host sem SSH. O que mudou é que o veredito agora vem de uma observação real e
declara o método, em vez de vir de um `inativo` inventado.

## Testes

`tests/test_servicos_ntp.py` — 12 casos:

```
OK  host COM systemd, tudo ativo: conforme (caso feliz)
OK  host COM systemd, ssh inactive: desvio REAL
OK  host COM systemd, telnet.socket active: desvio em proibidos
OK  host SEM systemd, sshd em /proc: veredito por processo, com motivo
OK  host SEM systemd, telnetd em /proc: NAO pode dar conforme
OK  host SEM systemd e nada visivel no /proc: desvio (olhou e nao ha processo)
OK  host SEM systemd e /proc ilegivel: nao_verificado (nao olhou)
OK  coleta vazia: nao_verificado
OK  NTP dessincronizado: desvio com a fonte no motivo
OK  sem systemd mas chrony sincronizado: conforme
OK  sem systemd e chrony dessincronizado: desvio
OK  systemctl responde 'unknown': nao conta como ativo
```

O caso feliz está lá de propósito: a correção não podia transformar host saudável
em `nao_verificado`.

## Compatibilidade

`inventario.servicos` mudou de formato? **Não** — continua lista de
`{nome, tipo, estado}`. Foram acrescentados `inventario.systemd.presente`,
`inventario.processos` e `inventario.ntp.motivo`. O contrato do laudo
(`host`/`inventario`/`conformidade`/`resumo`) está igual, e as outras regras não
foram tocadas.

---

# Anexo — o que o CI pegou antes da entrega (07/12/2026)

Depois das correções acima, o trabalho virou outro: **fazer o CI impedir que os defeitos
voltassem**. E ele achou coisas que eu não tinha visto.

## O CI não defendia nada

O job do metavm tinha um bloco inline que verificava o contrato do laudo e a idempotência
`exec1` ≡ `exec2`. **Ele não executava `tests/`.**

Consequência: qualquer regressão nas correções — o regex do `sshd`, os três estados de
serviço, o filtro de zumbi — passaria **verde**. A banca poderia reencontrar um defeito já
corrigido, e o CI teria dito que estava tudo bem.

## O que ele achou quando passou a rodar os testes

**1. `so.distribuicao` saía `nao_verificado` SEM motivo.**

```python
# antes
add("so.distribuicao", "ubuntu", so["distribuicao"],
    "conforme" if ... else ("desvio" if ... else nv), None)   # <- motivo None
```

Quando `/etc/os-release` não retorna `ID=`, o check caía em `nao_verificado` sem dizer por
quê. É o **mesmo pecado** que esta vaia cobrou no `ssh.login_de_root`, vivo em outra regra.
Só apareceu porque o gate novo passou a exigir motivo em **todos** os laudos versionados, e
não só nos dois do `exec1/exec2`.

Corrigido:

```python
else:
    add("so.distribuicao", "ubuntu", None, nv, None,
        "/etc/os-release não retornou ID= (arquivo ausente, sem permissão ou formato inesperado)")
```

**2. Dois testes só funcionavam na máquina do agente.**

`test_cliente.py` tinha **quatro caminhos absolutos** (`/home/ethos/.assistant/workspace/
work/{metacortex,ssh-lab}`) e `test_zombie.py` dependia de `os.fork` + `prctl` + `libc`.
No sandbox do agente as pastas existiam e os testes passavam; no runner do GitHub, não.

Reescritos sem dependência de ambiente: o `test_cliente` cria o binário falso com
`tempfile.mkdtemp()` e apaga no `finally`; o `test_zombie` valida a **regra** injetando o
estado do processo, em vez de forjar processos.

**3. O README do T03 mandava rodar um comando que não existe.**

Dizia:

```bash
python3 metavm.py check --baseline exemplos/baseline.yaml --inventario ... --saida ...
```

O CLI é posicional (`metavm <endereco> --chave ...`), a baseline é **fixa em código**, e os
arquivos em `exemplos/` **não são lidos por ninguém**. Uma banca que seguisse o README
receberia `error: the following arguments are required: --chave`.

README reescrito e validado por script: 37 verificações (cada argumento do CLI, cada uma das
11 regras, cada link relativo) contra o código real.

## O resultado

```
Manifests (schema + regras da casa)          success
metavm (testes + contrato + evidencia)       success
  [ok] Testes automatizados (5 suítes + auditoria)
  [ok] Contrato do laudo e idempotencia
  [ok] Regressao das correcoes cobradas (vaia 3)
Painel (somente leitura)                     success
```

## Por que isto está neste laudo

Uma correção que não tem teste volta na próxima alteração. O que a banca cobrou não foi só
o defeito — foi o método que deixou o defeito passar. O CI agora executa os testes a cada
push e tem um gate específico para as 5 correções desta devolutiva.

E o método pegou três defeitos **meus**, antes de chegarem à banca.

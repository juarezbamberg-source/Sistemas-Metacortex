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

## 8. Limites honestos

- **O `sshd -T` de sucesso foi exercitado** com o binário oficial do Ubuntu 24.04, mas
  executado fora do container (via loader da rootfs). Dentro do container, o caminho
  exercitado foi o de **falha** — que é o do relato.
- **O teste como `root` não completou**: o sshd foi subido com `PermitRootLogin=no`, então
  a conexão como root foi recusada. É defeito do meu roteiro de teste, não da ferramenta; o
  caso de sucesso está coberto pelos 8 testes automatizados e pela saída real do `sshd -T`.
- O motor SSH da ferramenta continua sendo `dbclient`/`ssh` via subprocess; nada de
  biblioteca externa.

---

## 9. Como reproduzir

```powershell
docker run -d --name t03 -p 2222:2222 ubuntu:24.04 sleep infinity
docker exec t03 bash -c "apt-get update -qq; apt-get install -y -qq openssh-server python3"
docker exec t03 bash -c "useradd -m -s /bin/bash ethos"
docker cp userkey t03:/root/userkey          # chave OpenSSH (ver armadilha 2 abaixo)
docker exec t03 bash -c "mkdir -p /run/sshd; ssh-keygen -A; /usr/sbin/sshd -p 2222"
docker exec t03 bash -c "python3 metavm.py 127.0.0.1 --porta 2222 --usuario ethos \
    --chave /root/userkey --ssh-cmd ssh"
```

Duas armadilhas que custaram rodadas e ficam registradas:

1. **`sshd` em container sem systemd** exige `mkdir -p /run/sshd`, senão:
   `Missing privilege separation directory: /run/sshd`. O pacote só cria o diretório via
   `systemd-tmpfiles`, que não roda num container com `sleep infinity`.
2. **Chave gerada por `dropbearkey` não serve para o OpenSSH.**
   `Load key: error in libcrypto` — o formato é binário do dropbear, não
   `-----BEGIN OPENSSH PRIVATE KEY-----`. Tem que ser `ssh-keygen`.

---

*Laudo de correção da vaia 3. Execuções reais, artefatos versionados em
`ticket-03-inventario-de-vm/evidencia/`.*

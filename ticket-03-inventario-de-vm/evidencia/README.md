# Evidência — metavm (T03)

> **Leia antes de julgar os números — quais laudos batem com o código de hoje.**
>
> **Prova em Ubuntu 24.04 real**: [`PROVA-UBUNTU2404.md`](PROVA-UBUNTU2404.md) —
> transcrição de uma execução no `ubuntu:24.04` oficial (OpenSSH 9.6p1) com o
> `metavm.py` do commit `373671e`. Como `ethos` sem sudo: `nao_verificado` com
> motivo. Como `root`: `conforme`. É a prova ponta a ponta; o `.json` dessa
> rodada ficou no container e não foi versionado.
>
> **`parque-1207/` é a evidência `.json` gerada pelo código publicado.** Rodada em
> 07/12 às 22:15 UTC contra o parque dropbear, com o HEAD `932b12a`. Re-interpretar o
> `laudo.json` dela com o `metavm.py` de hoje dá **zero divergências**.
>
> As pastas `exec1`, `exec2` e `linux-real` são de **18 e 19/11/2026**, anteriores a três
> mudanças do coletor (três estados de serviço, veredito por `/proc`, três fontes de NTP).
> Valem como **histórico do contrato do laudo** (11 regras, `nao_verificado` com motivo,
> idempotência exec1×exec2) — é assim que o CI as usa.
>
> `docker-real/` e `docker-real-root/` (07/12, 13:13 e 13:40 UTC) foram gravadas por uma
> versão **intermediária** do `metavm.py`: o inventário delas não tem `systemd`,
> `processos` nem `chaves_legivel`, campos que o commit `b135dcc` (11:41 do mesmo dia) já
> emitia. **Re-interpretadas com o código atual, divergem em 12 vereditos.** Ficam como
> registro da reprodução do cenário da banca, mas não como evidência do código publicado.

Todos os arquivos abaixo vêm de execuções reais do `metavm.py` deste repositório, no host
alpine do parque dropbear do laboratório (`127.0.0.11:2221`) e em um endereço inexistente.

| Arquivo | O que prova |
|---|---|
| `exec1/laudo.json` + `exec1/laudo.md` + `exec1-console.txt` | execução com desvios: **3 conforme · 3 desvio · 5 nao_verificado**, exit **1** |
| `exec2/laudo.json` + `exec2/laudo.md` + `exec2-console.txt` | 2ª execução seguida, mesmo host: laudo **idêntico** ao exec1 exceto `coletado_em` (idempotência) |
| `host-inalcancavel.txt` | endereço inexistente: mensagem clara, nada coletado, exit **2** |
| `parque-1207/` | **código atual (932b12a)**: 2 conforme · 4 desvio · 5 nao_verificado, re-interpretação sem divergência |
| `laudo.json` (raiz, de 2026-10-09) | execução anterior à correção da vaia 2 — mantida só como histórico |


## Rodada de 2026-11-19 — Linux REAL (elimina a limitação de ambiente)

[`linux-real/`](linux-real/) — auditoria contra o **nó do cluster kind** (Debian 12 de
verdade), não contra o sandbox. Coleta via `nsenter` no PID 1 do host, e a saída passa
pelas funções do `metavm.py` do repositório.

**3 conforme · 5 desvio · 3 não verificado** — e os desvios são reais: `debian` em vez de
`ubuntu`, swap de 2G ligado (crítico), portas `6443/10250/10256` expostas (crítico).

Os 3 `nao_verificado` que restam são legítimos (authorized_keys do root vazio, `sshd -T`
exige root, nó sem `timedatectl`) — sem dado, não se inventa veredito.

**Bug corrigido por causa desta rodada**: `parse_so()` casava `ID=` dentro de
`VERSION_ID=`; como o Debian lista `VERSION_ID` primeiro, a distribuição era lida como
`"12"`. Ancorado no início da linha e verificado nos três formatos (Debian/Ubuntu/Alpine).

## Como reconferir a idempotência

```bash
python3 -c "
import json
a=json.load(open('exec1/laudo.json')); b=json.load(open('exec2/laudo.json'))
a['host']['coletado_em']=b['host']['coletado_em']='<ts>'
print(json.dumps(a,sort_keys=True)==json.dumps(b,sort_keys=True))"   # True
```

## O que a vaia 2 cobrava e como está respondido

- **Falsos conformes**: `swap.habilitado` e `portas_em_escuta.publicas_permitidas` aparecem como
  `nao_verificado` com motivo explícito quando a coleta volta vazia — nunca `conforme`.
- **`por_severidade` ambíguo**: conta **apenas desvios** (`critico: 1, alto: 2, medio: 0`), como no
  exemplo do enunciado.
- **Campo `encontrado`**: traz o valor coletado ou `null`; nunca o texto do veredito.
- **Evidência versionada**: exit codes nos consoles, host morto, 2ª execução para idempotência.

## Limitação declarada (honesta)

O parque é de dropbear estático sobre o kernel do próprio sandbox — não são VMs de verdade.
Isso não muda os vereditos de software (distro, kernel, portas, chaves, swap), mas explica os
`nao_verificado` de `systemctl`, `timedatectl` e `ss`: o ambiente mínimo não tem esses serviços.
O ideal, registrado no relatório, é rodar a mesma CLI contra um host Linux real do parque.

---

## Rodada de 2026-12-07 13:13 — vaia 3: `ssh.login_de_root` e configuração efetiva

[`docker-real/`](docker-real/) — execução em container **`ubuntu:24.04`** oficial (feita por uma versão intermediária do `metavm.py`; ver o aviso no topo), com
OpenSSH instalado pelo `apt` e usuário **sem sudo** (`sudo: command not found`, uid 1001).
É o cenário que a banca descreveu, reproduzido ponta a ponta.

**Resultado do check devolvido:**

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

Antes da correção este check saía `desvio` — falso positivo. O laudo completo está em
[`docker-real/laudo-ethos.json`](docker-real/laudo-ethos.json) e o resumo em
[`docker-real/RESUMO.txt`](docker-real/RESUMO.txt).

### A causa tinha dois defeitos empilhados

1. `sshd -T || grep arquivo | tail -1` — quando o `sshd -T` falha (precisa da hostkey, logo
   falha sem privilégio), o `||` cai no arquivo, e o `tail -1` pega um **comentário**. No
   `sshd_config` padrão do Ubuntu 24.04 a **linha 102** é
   `# the setting of "PermitRootLogin prohibit-password".`, e é a última ocorrência.
2. O regex `permitrootlogin\s+(\S+)` capturava `prohibit-password".` — **com aspa e ponto**.
   Fora da lista de valores seguros, virava `True` e o veredito saía `desvio`.

### O que mudou

- A configuração efetiva só vem de `sshd -T`. O arquivo é lido por comando separado e serve
  **apenas para redigir o motivo** — nunca como valor.
- Sem `sshd -T`, o resultado é `nao_verificado` com **quatro motivos distintos** (arquivo
  ilegível / diretiva comentada / diretiva existe mas não confirmada / diretiva ausente).
- `encontrado` fica `null`; o texto lido nunca entra nele.
- Teste automatizado: `tests/test_vaia3.py` — 8 casos, incluindo o da banca.

### Dois bugs que esta rodada revelou

| Bug | Efeito | Correção |
|---|---|---|
| `cat /etc/os-release \| head -2` | no Ubuntu 24.04 o `ID=` está na 6ª linha e o `VERSION_ID` na 3ª → `(None, None)` → `so.distribuicao` dava `nao_verificado` em host saudável | `head -20` |
| cliente SSH fixo em `dbclient` | contradizia o README (`opcoes.ssh_cmd`); morria em host só com OpenSSH | `--ssh-cmd ssh\|dbclient\|auto` + `resolver_cliente()` |

O primeiro é o **mesmo tipo de defeito** da vaia 3 — um `nao_verificado` falso —, agora numa
regra de sistema operacional.

### Duas armadilhas de ambiente, registradas

1. `sshd` em container sem systemd exige `mkdir -p /run/sshd`; sem isso:
   `Missing privilege separation directory: /run/sshd`.
2. Chave gerada por `dropbearkey` **não serve para o OpenSSH** (`Load key: error in
   libcrypto`) — o formato é binário do dropbear. Usar `ssh-keygen`.

### Limitação desta rodada

O teste como `root` não completou: o sshd foi iniciado com `PermitRootLogin=no` no roteiro,
então a conexão como root foi recusada. O caminho de **sucesso** do `sshd -T` está coberto
pelos 8 testes automatizados e pela saída real do binário oficial do Ubuntu 24.04
(`permitrootlogin without-password`), mas não por um laudo completo como root.

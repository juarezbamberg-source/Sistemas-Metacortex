# Auditoria final da devolutiva da banca — vaia 3

**Data:** 2026-12-07
**Pergunta do Juarez:** "posso entregar com a certeza que estes pontos TODOS foram saneados?"

Resposta curta: **sim.** A auditoria abaixo foi feita contra o `metavm.py` publicado no
repositório, não contra a minha memória do que eu escrevi.

---

## A devolutiva, decomposta em 5 exigências

> "Rodei o metavm.py num Ubuntu 24.04 com um usuário sem sudo e o ssh.login_de_root saiu
> como desvio, porque, quando o sshd -T falha, a coleta cai no grep do /etc/ssh/sshd_config
> com tail -1 e lê o comentário `# the setting of "PermitRootLogin prohibit-password".`
> como se fosse a diretiva. Faça a falta da configuração efetiva resultar em nao_verificado,
> com o motivo, em vez de usar o texto do arquivo como substituto."

| # | Exigência | Como foi verificado | Resultado |
|---|---|---|---|
| 1 | **Não** cair no `grep` do arquivo quando `sshd -T` falha | `grep "tail -1"` no arquivo → 0 ocorrências; canal `sshd` é só `sshd -T` | ✅ |
| 2 | **Não** ler o comentário como diretiva | caso A da auditoria: entrada = só o comentário literal do relatório → `nao_verificado` | ✅ |
| 3 | Falta de config efetiva → `nao_verificado` | casos A, C, F da auditoria | ✅ |
| 4 | ... **com o motivo** | todo `nao_verificado` sai com `motivo` não vazio (4 motivos distintos) | ✅ |
| 5 | Texto do arquivo **nunca** como substituto do valor | `root_login` só recebe `None` ou valor do `sshd -T`; `sshd_arq` só produz `motivo` | ✅ |

---

## Prova estrutural (leitura do código)

`root_login` tem exatamente **três** aparições no arquivo:

```
175:  root_login, root_motivo = None, None          <- inicializacao
195:  root_login = VALORES_SSHD[valor]              <- valor do sshd -T
225:  "ssh": {"login_de_root": root_login, ...}     <- uso
```

`sshd_arq` (o arquivo) aparece **duas** vezes:

```
62:   "sshd_arq": "grep -rhi ... || true"           <- coleta
200:  arq = (inv.get("sshd_arq") or "").strip()     <- so para o MOTIVO
```

Não existe caminho em que `sshd_arq` chegue a `root_login`. É impossível por construção.

E o `conferir()`:

```python
rl = inv["ssh"]["login_de_root"]
if rl is None:
    add("ssh.login_de_root", False, None, nv, None,
        inv["ssh"].get("login_de_root_motivo") or "configuração efetiva do sshd não obtida")
else:
    add("ssh.login_de_root", False, rl, "desvio" if rl else "conforme", None)
```

`None` → `nao_verificado` com motivo. Nunca cai num `else` que decida por conta própria.

---

## Prova por execução (18 casos adversariais)

`work/auditar_vaia3.py` alimenta `interpretar()` com as entradas e lê o veredito que a
`conferir()` produziu — sem simular o que eu acho que acontece.

| Cenário | Esperado | Obtido |
|---|---|---|
| sshd -T falhou + arquivo só com o comentário (o relato) | nao_verificado | ✅ |
| arquivo diz `PermitRootLogin yes`, sshd -T falhou | nao_verificado | ✅ |
| arquivo diz `PermitRootLogin no`, sshd -T falhou | nao_verificado | ✅ |
| ambos no arquivo, sshd -T falhou | nao_verificado | ✅ |
| sshd -T: `yes` | desvio / True | ✅ |
| sshd -T: `prohibit-password` | conforme / False | ✅ |
| sshd -T: `without-password` | conforme / False | ✅ |
| sshd -T: `no` | conforme / False | ✅ |
| sshd -T: `yes` **ignorando** comentário do arquivo | desvio / True | ✅ |
| sshd -T devolve a linha comentada | nao_verificado | ✅ |
| comentário com aspas, sshd -T falhou | nao_verificado | ✅ |
| sshd -T: `"yes"` (aspas) | nao_verificado | ✅ |
| sshd -T: `yes.` (ponto) | nao_verificado | ✅ |
| sshd -T: `prohibit-password".` (o lixo do relato) | nao_verificado | ✅ |
| sshd -T: `yesish` (desconhecido) | nao_verificado | ✅ |
| sshd -T: `YEs` (caixa alta deve valer) | desvio / True | ✅ |
| nada coletado | nao_verificado | ✅ |
| `sshd_arq` ausente do inventário | nao_verificado | ✅ |

**18/18.**

---

## O que a auditoria encontrou de NOVO (e foi corrigido)

A primeira correção não bastava. Havia um **segundo vazamento**, mais sutil:

```python
re.match(r'^permitrootlogin\s+(\S+)')     # \S+ = qualquer coisa sem espaco
```

Consequências:
- `prohibit-password".` → capturado com aspa e ponto → fora da lista de seguros → `desvio`
  (o bug original, ainda vivo se o texto chegasse pelo canal do `sshd -T`)
- `"yes"`, `yes.`, `yesish` → **qualquer token desconhecido virava "root liberado"**

**Correção:** o token é validado contra a tabela real do sshd (`VALORES_SSHD`). O que não
está lá → `nao_verificado` com motivo `valor não reconhecido`. Um valor que não se entende
não autoriza veredito — nem `desvio`, nem `conforme`.

---

## Prova em execução real

Dois laudos reais do container do Juarez, mesma máquina, mesmo usuário root:

| Configuração | `sshd -T` | Veredito |
|---|---|---|
| drop-in `PermitRootLogin yes` | `permitrootlogin yes` | **desvio** |
| drop-in removido | `permitrootlogin without-password` | **conforme** |

E o cenário do relato (sem sudo) sai `nao_verificado` com o motivo "a única ocorrência está
comentada — não é configuração efetiva".

---

## Regressão: nada que funcionava quebrou

- `tests/test_vaia3.py` — 12 casos, **todos passam**
- `tests/test_cliente.py` — **todos OK**
- Auditoria adversarial — **18/18**
- Os 8 casos originais da vaia 3 continuam passando
- As outras 10 regras da baseline não foram tocadas (diff mostra só o bloco do check)

---

## Onde está

- Código: `ticket-03-inventario-de-vm/metavm.py`
- Testes: `ticket-03-inventario-de-vm/tests/test_vaia3.py`
- Laudo: `docs/LAUDO-CORRECAO-VAIA3.md`
- Evidência: `ticket-03-inventario-de-vm/evidencia/docker-real/` e `docker-real-root/`

Commit final: `a31826c`. CI verde nos commits `1285e09` e `a31826c`.

# Curadoria — onde a spec errou e o que o agente entendeu diferente

> **Como este documento foi produzido.** É uma **reconstrução** feita em
> 2026-12-09 a partir do histórico de execução do projeto (laudos, commits e
> registros da conversa de trabalho). Não é um registro escrito durante o
> desenvolvimento: ninguém anotou na hora. Onde a data é aproximada, está dito.
> O que ele **não** faz é inventar: cada item abaixo corresponde a um defeito
> que deixou rastro verificável no repositório (commit, laudo ou teste).

O enunciado do T03 pede explicitamente esta curadoria: *"onde a spec precisou ser
corrigida durante a implementação e o que o agente entendeu diferente do que você
escreveu"*. Está separada em duas partes porque são dois fenômenos distintos:
a spec estava errada, ou a spec estava certa e a implementação a traiu.

---

## Parte 1 — A SPEC precisou mudar

### 1.1 O veredito `nao_verificado` não existia no primeiro desenho

**O que a spec dizia.** A primeira versão da conformidade tinha dois vereditos:
`conforme` e `desvio`. O raciocínio era "ou está no padrão ou não está".

**Por que estava errada.** Um usuário sem privilégio não consegue ler a
configuração efetiva do `sshd`. Com dois vereditos, esse caso só podia virar
`desvio` (falso positivo) ou abortar a execução inteira (inútil em produção).
A banca reproduziu exatamente isso: num Ubuntu 24.04 sem sudo, `ssh.login_de_root`
saía `desvio` quando a verdade era "não deu para ver".

**O que a spec virou.** Três vereditos, com `nao_verificado` obrigatoriamente
acompanhado de **motivo**. O enunciado confirma essa escolha: *"Reportar isso como
conforme seria falso, e abortar a execução inteira não ajudaria ninguém."*

**Rastro:** `spec/TRD-ADRs.md`, ADR sobre o veredito; `docs/LAUDO-CORRECAO-VAIA3.md`.

### 1.2 `por_severidade` contava tudo, e o enunciado conta só desvios

**O que a spec dizia.** `por_severidade` somava as regras por severidade,
incluindo as conformes.

**Por que estava errada.** O exemplo do enunciado mostra
`"por_severidade": {"critico": 2, "alto": 1, "medio": 1}` num laudo com
**4 desvios** — ou seja, conta desvios. Contar tudo produz um número que não
responde à pergunta do plantão ("quantos problemas críticos eu tenho?").

**O que a spec virou.** `por_severidade` conta **apenas desvios**.

**Rastro:** `docs/` (vaia 2), `test_entrega.py` verifica a soma.

### 1.3 A baseline era código; virou arquivo

**O que a spec dizia.** As 11 regras moravam num dicionário dentro do `metavm.py`.

**Por que estava errada.** O enunciado mostra `baseline.yaml` como **arquivo** e o
ticket se chama "inventário e **drift**" — drift é desvio *contra um padrão
declarado*. Com o padrão no código, mudar o esperado exigia editar o programa.
Pior: havia uma pasta `exemplos/` com um `baseline.yaml` de **outro desenho**
(`perfis` com `extends`), que ninguém lia e que contradizia o enunciado.

**O que a spec virou.** `baseline.yaml` é a fonte: o `metavm` lê dele o esperado e a
severidade. A baseline embutida fica como fallback, e um teste prova que as duas
têm exatamente as mesmas 11 regras.

**Rastro:** `tests/test_baseline_yaml.py`, commit que remove `exemplos/`.

---

## Parte 2 — A spec estava certa e a implementação a traiu

Esta é a parte mais útil: os defeitos que passaram por todos os testes porque o
teste perguntava a coisa errada.

### 2.1 `conforme` sem ter conseguido olhar (a família inteira)

**A spec dizia:** `conforme` = a regra foi verificada e está no padrão.

**O que o código fazia:** em cinco lugares, tratava **ausência de dado** como
**ausência de problema**:

| Regra | O que acontecia |
|---|---|
| `ssh.login_de_root` | lia o **comentário** do `sshd_config` como se fosse diretiva |
| `servicos.proibidos` | `systemctl` respondia `desconhecido` → não entrava na lista → `conforme` |
| `portas.somente_rede_interna` | `ss`/`netstat` mudos → `conforme` |
| `chaves_ssh.emitidas_por` | `authorized_keys` ilegível e lido-e-vazio eram a mesma coisa |
| `so.distribuicao` | `nao_verificado` **sem motivo** quando o `os-release` não era lido |

**Por que os testes não pegaram.** Cada teste verificava uma regra isolada com o
dado presente. Nenhum perguntava "e quando o dado **não** vem?". O defeito não
estava na regra: estava no padrão de raciocínio aplicado a todas.

**A correção foi de método, não de instância:** todo veredito `conforme` passou a
exigir prova de que se olhou. Foi preciso varrer a **família**, não só o caso que
a banca apontou.

**Rastro:** `tests/test_ausencia_comprovada.py` (13 casos), commits
`932b12a` e anteriores.

### 2.2 O motivo mentia sobre o que viu

**A spec dizia:** o motivo do `nao_verificado` explica por que não deu para verificar.

**O que o código fazia:** escrevia *"a **única** ocorrência de PermitRootLogin
está comentada"*. O `sshd_config` do Ubuntu 24.04 tem **duas** (linhas 42 e 90).

**Por que o teste não pegou.** O teste verificava que existia um motivo, não que o
motivo era **verdadeiro**. Um motivo plausível passava.

**Como apareceu.** Só apareceu quando o `metavm` rodou num Ubuntu 24.04 real e a
saída foi lida linha a linha — o veredito estava certo e a justificativa, errada.
É o mesmo vício da seção 2.1, só que no texto em vez do veredito.

**Rastro:** commit `373671e`, `evidencia/PROVA-UBUNTU2404.md`.

### 2.3 A evidência era de um código que não existia mais

**A spec dizia:** a evidência em `evidencia/` mostra o comportamento da ferramenta.

**O que havia:** as pastas `docker-real/` e `docker-real-root/` se declaravam a
evidência do código atual, mas foram geradas por uma versão **intermediária**. O
inventário delas não tinha campos que o código daquele mesmo dia já emitia.
Re-interpretadas com o código de hoje, divergem em **12 vereditos**.

**Por que ninguém viu.** A evidência nunca era re-lida pelo próprio código. Ela
era um arquivo morto ao lado.

**A correção:** um gate que re-interpreta cada laudo declarado atual e falha se
divergir — testado **negativamente**, apontando para a pasta velha.

**Rastro:** `tests/test_evidencia_reinterpreta.py`, commit `6dabffd`.

### 2.4 O validador de entrega entrava em recursão

**O que acontecia:** `test_entrega.py` roda `tests/test_*.py` — incluindo a si
mesmo. Cada chamada abria outra, até estourar o timeout.

**Por que não quebrou tudo:** rodava no meu ambiente, onde o timeout de 180s
simplesmente matava a cadeia e o resultado parecia "lento", não "quebrado".

**Rastro:** commit `0e7d7b6`.

---

## O que essa curadoria diz sobre o processo

O padrão que se repete: **o defeito nunca estava onde o teste olhava.** Testes
verificavam instâncias; o erro era a regra geral por trás delas. E a evidência
nunca era executada — era arquivo decorativo.

O que mudou de fato não foi a quantidade de testes, mas a pergunta que eles fazem:
*"o que este veredito afirma, e eu tenho prova disso?"* antes de *"a regra
funciona com um dado normal?"*.

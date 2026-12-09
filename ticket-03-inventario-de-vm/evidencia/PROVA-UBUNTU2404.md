# Prova em Ubuntu 24.04 real — 09/12/2026

Execução no container Docker do Juarez (`ubuntu:24.04`, OpenSSH_9.6p1
Ubuntu-3ubuntu13.20), kernel 6.6.87.2-microsoft-standard-WSL2, com o
`metavm.py` do commit **`373671e`** (o publicado).

Este arquivo é a **transcrição** da saída. Não há laudo `.json` versionado desta
rodada: os laudos ficaram no container e não foram copiados para cá. O que está
abaixo é o que a saída realmente imprimiu — nada foi completado por inferência.

## O cenário da vaia 3: usuário sem privilégio

`docker exec -u ethos uc24 bash /tmp/lab24/rodar.sh ethos`

```
=== ambiente ===
  script rodando como: ethos (uid=1001)
NAME="Ubuntu" VERSION_ID="24.04"

=== o teste que IMPORTA: sshd -T do lado de la', como ethos ===
    NAO CONSEGUIU
    => o metavm tem que cair em nao_verificado COM motivo

=== resultado (laudo em /tmp/laudo-ethos) ===
  ssh.login_de_root -> nao_verificado
    encontrado: None
    motivo    : sshd -T indisponível e as 2 ocorrências de PermitRootLogin
                estão comentadas no sshd_config — nenhuma é configuração efetiva
  resumo: {'conforme': 4, 'desvio': 3, 'nao_verificado': 4,
           'por_severidade': {'critico': 2, 'alto': 1, 'medio': 0}}
```

**O que isto prova.** Antes da correção, este mesmo cenário devolvia `desvio` —
o falso positivo da banca. Agora devolve `nao_verificado` com motivo, `encontrado`
nulo, e o motivo conta as **2** ocorrências comentadas (linhas 42 e 90 do
`sshd_config` do Ubuntu 24.04) em vez de dizer "a única".

## O controle: quando a config efetiva pode ser lida

`docker exec -u root uc24 bash /tmp/lab24/rodar.sh root`

```
=== o teste que IMPORTA: sshd -T do lado de la', como root ===
    CONSEGUIU -> permitrootlogin without-password
    => o metavm tem o valor efetivo e DECIDE

=== resultado (laudo em /tmp/laudo-root) ===
  ssh.login_de_root -> conforme
    encontrado: False
    motivo    : (sem motivo — veredito decidido)
  resumo: {'conforme': 5, 'desvio': 3, 'nao_verificado': 3,
           'por_severidade': {'critico': 2, 'alto': 1, 'medio': 0}}
```

**O que isto prova.** Com `sshd -T` funcionando, o detector **decide**: `conforme`
com `encontrado: False`. Não é um detector que só sabe dizer "não sei", nem um
que acusa por hábito. `without-password` é alias de `prohibit-password` no
OpenSSH e está no conjunto de valores aceitos (`VALORES_SSHD`).

## A diferença que sustenta o teste

```
=== 11. sshd -T roda como cada um? (a diferenca que o teste prova) ===
  como ethos: FALHOU
  como root: permitrootlogin without-password
```

No mesmo host, no mesmo instante. `ethos` (uid 1001, sem sudo) não consegue rodar
`sshd -T`; `root` consegue. Isso não é falta de permissão de arquivo: o manual do
OpenSSH (`-h host_key_file`) diz que a opção "must be given if sshd is not run as
root", porque a hostkey não é legível por mais ninguém. `chmod` na hostkey não
resolveria; conectar como root resolve.

## Achado desta rodada

O motivo dizia *"a única ocorrência de PermitRootLogin está comentada"*, mas o
`sshd_config` do Ubuntu 24.04 tem **duas** (linhas 42 e 90). O veredito estava
certo e a justificativa mentia sobre o que foi visto — o mesmo vício que a vaia 3
cobrou, agora no texto. Corrigido no commit `373671e`: o motivo agora conta.

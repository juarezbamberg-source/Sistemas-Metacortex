# Inventário de picoclaw-03ec9e20-7bd5fc8dcb-zrpc9 (127.0.0.1)
Coletado em 2026-12-07T22:15:11Z · baseline Metacortex v1 (11 regras)

## Desvios

| Severidade | Regra | Esperado | Encontrado |
|---|---|---|---|
| alto | so.distribuicao | ubuntu | alpine |
| alto | so.versao_minima | 22.04 | 3.24.3 |
| alto | servicos.ativos | ['ssh', 'containerd', 'node_exporter', 'chrony'] | [] |
| critico | chaves_ssh.emitidas_por | metacortex-platform | ['ethos@picoclaw-03ec9e20-5d5f656677-94qr5'] |

## Não verificado

| Regra | Motivo |
|---|---|
| swap.habilitado | swapon não retornou dados neste host |
| portas_em_escuta.publicas_permitidas | ss/netstat não retornaram dados |
| portas_em_escuta.somente_rede_interna | ss/netstat não retornaram dados — não há como afirmar onde as portas escutam |
| ssh.login_de_root | sshd -T indisponível e sshd_config ilegível (usuário sem privilégio para ler a config efetiva) |
| ntp.sincronizado | estado de sincronização NTP não determinável: timedatectl presente mas inoperante (host sem systemd); chronyc ausente; ntpq ausente |

## Conforme

kernel.versao_minima · servicos.proibidos

**Resumo: 2 conforme · 4 desvio · 5 não verificado**
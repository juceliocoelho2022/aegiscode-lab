# Agent Sandbox v0.5.0 — experimental

## Preparação (Windows / IntelliJ)
1. Inicie Docker Desktop com containers Linux e WSL2/virtualização disponíveis.
2. Confirme `docker version` e `docker info --format '{{.OSType}}'` (linux).
3. Na raiz do projeto, execute `docker build --platform linux/amd64 -t aegiscode-blood:0.0.26 ./sandbox`.
   O build exige rede e baixa dependências Ubuntu e a distribuição oficial Blood 0.0.26 Linux x86_64.
   O SHA-256 fixado é publicado em https://github.com/anomalyco/blood/releases/tag/v0.0.26.
   Não há download automático no comando validate; a imagem local precisa existir.
4. Execute `py -3 -m aegiscode sandbox analyze --project aegis_security`.
5. Execute `py -3 -m aegiscode sandbox validate --project aegis_security --approved --run --timeout 180`.
6. Consulte `py -3 -m aegiscode sandbox history` e atualize o dashboard.

## Controles
- Apenas daemon Linux local e imagem local escolhida pelo operador; tag resolvida para ID SHA-256.
- Recusa imagens com volumes declarados. Nenhum bind mount, socket Docker, device ou porta publicados.
- Snapshot tar determinístico via stdin: apenas fontes .blood de primeiro nível, até 64 arquivos,
  256 KiB por arquivo e 4 MiB no total. Rejeita links detectados e manifesto ausente.
- Cada etapa usa container distinto: probe, check, test e run opcional.
- Perfil offline: análise lexical de nomes std.sys conhecidos; nomes negados bloqueiam o fluxo.
  Não detecta aliases, imports indiretos, efeitos transitivos, macros ou todas as sintaxes.
- Docker: UID 10001, cap-drop ALL, no-new-privileges, root somente leitura, network none,
  tmpfs limitado /work e /tmp; CPU 0.5/1/2, RAM 512/1024/2048 MiB, swap igual à RAM, 128 PIDs.
- Antes de iniciar cada etapa, o CLI compara a configuração persistida pelo Docker com os limites e restrições esperados; divergências bloqueiam a execução.
- Probe dentro do container verifica UID, CapEff, NoNewPrivs, mount raiz ro, somente loopback
  e /work gravável. Não constitui prova de isolamento absoluto nem verifica os limites de cgroup diretamente.
- Timeout por etapa entre 1 e 600s; tarefas subsequentes bloqueadas em erro.
  Captura limitada aos primeiros 32 KiB por etapa. Remove container e verifica ausência; falha
  de limpeza recebe CLEANUP_UNVERIFIED (verifique manualmente o nome no histórico).
- Não existe execução de sandbox pela API HTTP nem execução autônoma de respostas de IA.

## Auditoria
Tabela sandbox_runs(id PK, payload JSON) no SQLite já existente. Guarda hash do snapshot,
ID da imagem, parâmetros, decisão lexical, saída, código de retorno e limpeza por etapa.
Não registra solicitações recusadas antes de formar snapshot, nem garante persistência em
interrupção abrupta do host. A integridade SHA-256 não autentica o banco.
O painel lista as últimas 50 execuções.

## Limites e validação
Docker é uma camada de isolamento, não uma garantia contra código malicioso, falhas no kernel
ou imagens comprometidas; confie no daemon, mantenha o Docker atualizado e use uma máquina de teste.
A imagem base Ubuntu e pacotes APT não estão fixados por digest; o compilador está fixado por hash.
Este pacote não inclui binários Docker/Blood. O Dockerfile, integração nativa e instruções
devem ser validados na sua máquina; o ambiente de preparação não tem Docker nem Blood.
Os testes unitários simulam o daemon. Workflow GitHub Actions manual testa build e execução real.
O projeto aegis_security é didático, não implementa a política de runtime.

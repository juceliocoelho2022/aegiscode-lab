# Multi-Agent Orchestration — v0.7.0 (experimental)

## Visão e papéis
O orquestrador utiliza um único modelo instalado no Ollama local por workflow,
com seis instruções de papel distintas e chamadas sequenciais: planner, blood_dev,
qa, security, reviewer e supervisor. Isso é colaboração simulada por papéis,
não seis modelos independentes nem execução paralela. A sequência é fixa;
nenhum modelo cria comandos, ferramentas, atores ou etapas executáveis.
O supervisor sintetiza divergências, não decide autorização.

## Fluxo de uso no Windows
1. Verifique `ollama list` e `py -3 -m aegiscode ai models`.
2. Crie sem chamar modelo:
   `py -3 -m aegiscode orchestrate create --model qwen2.5:3b --task "Revise a soma" --project aegis_math --source main.blood`
3. Use o ID devolvido, por exemplo `py -3 -m aegiscode orchestrate resume 1 --one-step`.
   Sem --one-step, o CLI tenta concluir a sequência. Alternativamente, start cria e retoma em uma chamada.
4. `orchestrate show ID` mostra propostas e métricas; `orchestrate audit ID` verifica e lista eventos;
   `orchestrate history` lista os 30 workflows mais recentes.
5. Se PAUSED, use resume. Se RUNNING por encerramento abrupto, confirme que o processo
   anterior parou antes de `orchestrate recover ID --confirm-stopped`, depois retome.
   Um token de claim invalida resultados antigos após recuperação.
6. Ao chegar a PENDING_REVIEW, revise cada proposta e confirme/rejeite manualmente
   `orchestrate approve ID --note "Revisado"` / `orchestrate reject ID --note "Motivo"`.
   Se houver truncamento, approve exige --acknowledge-partial. Aprovar não compila nem
   executa alterações. Use os workflows confiáveis ou a sandbox independente para
   validação posterior em código revisado.
7. Abra o dashboard local com `py -3 -m aegiscode serve`, seção Multi-Agent Orchestration.

## Orçamento e recursos
- Cada chamada reserva uma quota de output antes de contactar o Ollama, dentro
  do orçamento de 8192 tokens de saída solicitados; padrão 4096, quota 512.
- O orçamento precisa cobrir seis etapas. Reservas são conservadoras e não são
  devolvidas, mesmo para tentativas falhas, interrompidas ou sem contagem.
- Até 12 tentativas por workflow. Se exceder a reserva ou tentativas, BUDGET_EXHAUSTED;
  crie uma nova investigação com orçamento adequado. Não há expansão automática.
- Cada chamada solicita num_predict=quota, num_ctx=4096, stream=false e keep_alive=0.
  O contexto é limitado por caracteres (tarefa 1500, fonte 3000, cada proposta anterior
  700), não tokenizer exato. O modelo pode truncar entradas e não obedecer instruções.
- Registra eval_count e prompt_eval_count reportados pelo servidor quando disponíveis;
  contagem ausente é marcada unknown_usage; reserva inclui tentativas falhas.
  Não há limite rígido de uso total de tokens de entrada, RAM, tempo de CPU ou custo.
  O timeout HTTP é por chamada (1–300s), não um prazo global de execução.
- Resposta não textual, ferramenta, done falso, contagem superior à quota ou
  metadados inválidos pausam o workflow. done_reason length/max_tokens marca truncamento,
  que não implica qualidade, e exige confirmação humana explícita para aprovação.
- O modelo local pode produzir código incorreto ou inseguro. A seleção de modelo
  instalado e o endpoint loopback não garantem que a configuração do servidor não
  encaminhe dados remotamente. Use somente instalação/modelos confiáveis.

## State machine e persistência
READY -> RUNNING -> READY (próximo papel) ... -> PENDING_REVIEW -> APPROVED/REJECTED.
RUNNING -> PAUSED em falha/interrupção ou recuperação manual confirmada;
PAUSED -> RUNNING em nova tentativa. READY/PAUSED -> BUDGET_EXHAUSTED se não houver reserva.
A claim usa BEGIN IMMEDIATE no SQLite e commit antes da chamada; nenhum bloqueio
do banco fica aberto durante o HTTP. Um resultado de token obsoleto é recusado.
A recuperação manual não cancela uma requisição remota; operador deve confirmar
que o processo anterior parou. As reservas anteriores são mantidas.

## Modelo de dados
- orchestration_runs(id PK, state JSON): snapshot do contexto, hash, tarefa,
  modelo, orçamento, quotas, tentativas, etapas, checkpoint e decisão.
- orchestration_events(run_id, seq PK composta, event, created, state_digest,
  previous_digest, event_digest): trilha encadeada local SHA-256.
Cada mutação verifica a cadeia, hash do último estado e contexto; eventos e
checkpoint são atualizados na mesma transação. O histórico identifica AUDIT_INVALID.
Não é assinatura digital nem prova contra usuário que controla e recalcula o DB,
não retém versões completas de cada estado histórico, e não é controle de acesso.
A API HTTP continua somente leitura, não expõe o contexto bruto ou token de claim;
tarefas/propostas ainda podem conter dados sensíveis. Não publique a base local.
O snapshot salva apenas o trecho da fonte; metadado truncated indica corte.

## Quality Gate
`pwsh -File .\Test-AegisCode.ps1 -MultiAgent -Model qwen2.5:3b`
A etapa real requer Ollama e modelo local; PENDING_REVIEW é sucesso de orquestração,
não aprovação de conteúdo. O módulo didático aegis_agents só demonstra regras de
reserva e revisão; a máquina de estados real é Python/SQLite.
Testes de regressão simulam o backend Ollama, verificam concorrência, recuperação,
budget fail-closed, integridade, truncamento, decisões e API. O teste real Ollama,
o instalador PowerShell e a compilação Blood precisam de validação local.

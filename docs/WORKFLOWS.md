# Workflow Quality Gate — v0.4.0

## Regra de negócio
1. O operador declara explicitamente que confia no projeto com --trusted; não execute testes de terceiros automaticamente.
2. Um projeto deve ser um diretório válido dentro do workspace, com package.blood.
3. Check precede test. Run é opcional (--run) e só ocorre depois de ambas as etapas aprovadas.
4. Cada tentativa real usa Blood via subprocesso e registra a saída no histórico já existente.
5. A primeira falha, timeout ou indisponibilidade interrompe o fluxo; etapas posteriores são SKIPPED.
6. Uma assinatura SHA-256 registra nomes e bytes das fontes .blood de primeiro nível (até 128 arquivos, 256 KiB cada). Mudanças observadas entre etapas bloqueiam o fluxo.
7. O dashboard mostra somente o histórico: não executa workflows pela API.
8. A aprovação de uma proposta de IA continua sem provocar execução de código.

## Modelo de dados
- workflows: id (PK), created, finished, project, source_sha256, status, steps (JSON), reason.
- steps: command, status, run_id (referência lógica ao id da tabela runs existente).
- runs: registros individuais do compilador.
- agent_proposals: revisão humana independente dos workflows.

PASS significa que todos os comandos solicitados retornaram exit code zero sem mudança observada nas fontes monitoradas.
FAIL significa que uma etapa não passou; BLOCKED informa mudança detectada; ERROR informa falha operacional.
INTERRUPTED representa cancelamento detectado. Encerramento abrupto do processo pode deixar RUNNING; não é retomado ou aprovado automaticamente.

## Limitações reais
A assinatura abrange apenas arquivos .blood da raiz do projeto, não dependências, subdiretórios, executáveis nem configuração de máquina.
Não impede condições de corrida ou alterações restauradas entre verificações. Não é assinatura criptográfica autenticada.
Blood check/test/run podem executar código ou acessar recursos como o usuário local. Timeout por etapa não isola recursos ou termina necessariamente processos descendentes.
Não execute propostas de IA sem revisão e não use dados sensíveis.
Não é uma sandbox real; isolamento fica para uma evolução posterior.
O módulo aegis_workflow demonstra a lógica como funções puras e não controla o runtime Python.

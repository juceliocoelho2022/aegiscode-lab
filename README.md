# AegisCode Lab v0.9.0
Laboratório independente para aprender programação orientada a agentes, Blood, QA e governança de código. Idealizado para portfólio de Jucelio Coelho.

## Requisitos e início (Windows)
Python 3.10+; sem bibliotecas Python externas. No PowerShell, abra a pasta extraída.
```powershell
py -3 -m aegiscode serve
```
Abra http://127.0.0.1:8765. Para outro número de porta: `py -3 -m aegiscode serve --port 8766`.
Em Linux/macOS substitua `py -3` por `python3`. O painel funciona sem Blood.

### Integração real com Blood
Instale o compilador somente pelos canais oficiais: https://blood-lang.org/ e https://github.com/anomalyco/blood.
Windows é experimental. Consulte a documentação da versão instalada; não vendemos nem incluímos o compilador.
Após adicionar Blood ao PATH, em outro terminal:
```powershell
py -3 -m aegiscode version
blood new blood_demo
py -3 -m aegiscode check --project blood_demo
py -3 -m aegiscode test --project blood_demo
```
O projeto Blood é gerado pelo próprio compilador para adaptar-se à versão instalada. O histórico fica em `~/.aegiscode/history.sqlite3`.
`py -3 -m aegiscode export relatorio.json` exporta as últimas 10 mil execuções.
`py -3 -m aegiscode policy offline Clock Net` simula uma política (DENY).
Opção global `--db caminho.sqlite3` deve preceder o subcomando.

## Arquitetura
- Dashboard HTTP somente leitura em localhost, HTML/CSS/JS sem dependências externas.
- Python CLI: adaptador de subprocesso do compilador, lista fixa de comandos, timeout, histórico SQLite.
- Simulador: compara conjunto solicitado com perfil permitido; não invoca Blood nem altera permissões.
- Armazenamento: tabela runs(id PK, created, command, project, status, exit_code, duration_ms, output).
- Cada registro corresponde a uma tentativa de comando real; PASS depende de exit code zero; UNAVAILABLE não conta como aprovação.

## Segurança / limitações
Não é plataforma de produção, sandbox ou serviço multiusuário. A política é conceitual; Fs não distingue leitura de escrita. Não execute comandos em projetos desconhecidos: testes podem executar código com suas permissões. Timeout não é isolamento nem garante encerramento de descendentes. Resultados e caminhos podem conter informações sensíveis, não publique o banco sem revisão. Logs persistidos são limitados aos últimos 16 mil caracteres da saída; subprocesso ainda usa memória para capturar saída. Não há autenticação: mantenha o painel local, não exponha porta.
Blood é pré-alfa. A integração real depende da instalação local e deve ser validada no seu ambiente. Não há execução autônoma; a integração Ollama experimental está descrita na seção v0.3.0.

## Testes
```powershell
py -3 -m unittest discover -s tests -v
```
Os testes do adaptador usam mocks; não substituem teste com o compilador real.

## Roadmap
- 0.2: biblioteca de exemplos compilados, matrizes de compatibilidade, documentação de effects.
- 0.3: integração opcional com modelos locais, aprovação humana e registro de propostas.
- 0.4: workflows de validação local, interrupção na primeira falha e auditoria de etapas.
- Futuro: isolamento real de processos e limites de recursos (ainda não implementados).
- 0.5: integração CI, comparação de linguagens e relatórios de benchmarks reproduzíveis.

## Correções da versão 0.1.1
- Fechamento explícito de todas as conexões SQLite após transações, incluindo exceções. Evita bloqueio de arquivos temporários no Windows.
- Teste de regressão verifica cada conexão fechada e a remoção do banco temporário.

## Blood Compiler Studio 0.2.0

```powershell
py -3 -m aegiscode doctor
py -3 -m aegiscode projects
py -3 -m aegiscode serve
```

O painel tem inventário de projetos, editor local com destaque heurístico de sintaxe, exportação de código, console de histórico, diagnóstico do PATH e três temas. Para criar um projeto Blood real: `py -3 -m aegiscode new meu_projeto`.
Para executar código local confiável: `py -3 -m aegiscode run --project aegis_math --trusted`.

### Quality Gate nativo no Windows

```powershell
pwsh -File .\Test-AegisCode.ps1 -Blood
```

Executa Python e `blood check`, `blood test` e `blood run` para os módulos incluídos. Sem `-Blood`, executa apenas Python. O CI existente continua testando Python em Linux/Windows. Não instala ferramentas automaticamente. O novo módulo Blood não foi compilado no ambiente de empacotamento; requer a validação local com Blood 0.0.26.

### Segurança
O servidor continua limitado a localhost. A API é somente leitura; o workspace selecionado é considerado confiável e não deve conter segredos em fontes Blood. Rejeita caminhos fora do projeto, links e arquivos acima de 256 KiB; não é sandbox nem proteção contra corridas de filesystem provocadas por outros processos locais. O editor não altera arquivos no disco nem executa código pela web. Consulte docs/STUDIO.md.

## Blood AI Agent Engineering v0.3.0

O assistente usa Ollama em 127.0.0.1:11434, sem dependências Python adicionais.
Confira modelos locais com `ollama list` e `py -3 -m aegiscode ai models`.
Exemplo com modelo previamente instalado:

```powershell
py -3 -m aegiscode ai ask --model qwen2.5:3b --mode review --task "Explique a funcao somar" --project aegis_math --source main.blood
py -3 -m aegiscode ai history
py -3 -m aegiscode ai approve 1
```

Use o ID exibido por ask. Modo explain permite --run-id ID para anexar saída de uma verificação registrada.
Outros modos: generate, tests e review. Aprovação e rejeição são decisões de auditoria, não autorização automática de execução.
O conteúdo da resposta deve ser revisado. O modelo não possui ferramentas. Nenhum arquivo é modificado automaticamente.
Contexto de fonte e log é previamente limitado a 4000 caracteres; o banco registra seu SHA-256, tarefa, resposta e decisão.
A resposta pode repetir dados de contexto. Não envie senhas, tokens ou dados pessoais.
O filtro de nomes cloud e o endpoint fixo não garantem que uma instalação Ollama customizada não encaminhe requisições: use modelo e configuração realmente locais.
O hash verifica consistência, não autenticação nem proteção contra alteração do próprio banco.
Prompt de separação de dados e ausência de ferramentas reduzem risco de prompt injection; não o eliminam.
A v0.3.0 corrige HTTPError não fechado nos testes de API no Python 3.15.
O exercício Blood aegis_policy demonstra uma regra conceitual de aprovação; não é uma política de segurança real.

```powershell
pwsh -File .\Test-AegisCode.ps1 -Blood
pwsh -File .\Test-AegisCode.ps1 -AI -Model qwen2.5:3b
```

O gate AI é opcional e gera apenas uma proposta pendente. Não baixa modelos. Os testes Python usam doubles do Ollama;
compilação Blood e a conexão real Ollama requerem verificação no ambiente do usuário.


## Workflow Quality Gate v0.4.0

```powershell
py -3 -m aegiscode workflow validate --project aegis_math --trusted
py -3 -m aegiscode workflow validate --project aegis_workflow --trusted --run
py -3 -m aegiscode workflow history
py -3 -m aegiscode workflow show 1
```

O fluxo executa check e test, e somente executa run se solicitado explicitamente e as etapas anteriores passarem.
Use o ID retornado pelo comando validate ao consultar show. Cada etapa tem ID do histórico de comandos, resultado e estado; uma falha impede as demais.
O SHA-256 das fontes Blood de primeiro nível (inclusive manifesto) é comparado antes e depois de cada etapa. Alterações detectadas bloqueiam o fluxo.
Não é atestado de integridade de dependências, sandbox, nem controle contra ataques simultâneos de filesystem.
A validação usa o mesmo banco SQLite existente. O painel é somente leitura.
O exemplo aegis_workflow possui seis testes de regras conceituais, a validar com Blood real.
Consulte docs/WORKFLOWS.md.


## v0.5.0 — Agent Sandbox (experimental)

O novo CLI sandbox é separado do workflow nativo. A execução requer Docker local Linux,
imagem confiável e confirmação explícita. Não há fallback nativo.

```powershell
py -3 -m aegiscode sandbox analyze --project aegis_security
docker build --platform linux/amd64 -t aegiscode-blood:0.0.26 ./sandbox
py -3 -m aegiscode sandbox validate --project aegis_security --approved --run --timeout 180
py -3 -m aegiscode sandbox history
```

O build baixa o Blood Linux 0.0.26 com SHA-256 fixado na release oficial.
Durante a execução o Docker recebe somente um snapshot tar das fontes do primeiro nível
via stdin, sem montagem do workspace. A imagem deve estar instalada localmente.
A análise lexical de capabilities não é um analisador semântico nem controle de acesso.
O Docker aplica limites reais configurados, mas não constitui proteção absoluta contra
código hostil ou falhas do daemon/kernel. Use somente projetos e imagens confiáveis.
O dashboard mantém acesso somente leitura ao histórico.
Veja docs/SANDBOX.md.

## v0.6.0 — WebAssembly Engineering

Laboratório de ABI i32, compilação Blood freestanding e execução Node.js / navegador.
O compilador Blood 0.0.26 e LLVM (clang e wasm-ld) devem estar disponíveis no PATH, além de Node.js.

```powershell
py -3 -m aegiscode wasm doctor
py -3 -m aegiscode wasm validate --trusted --timeout 180
py -3 -m aegiscode wasm validate --trusted --compare --timeout 180
py -3 -m aegiscode wasm history
py -3 -m aegiscode serve
```

Abra http://127.0.0.1:8765/wasm-lab e selecione o artefato WASM gerado pelo CLI.
O navegador usa um Worker e não envia o arquivo. A comparação nativa é opcional e executa
uma biblioteca local confiável em subprocesso Python: não é a sandbox Docker.
A sandbox Docker mantém todos os controles anteriores com o cache corrigido em /tmp/blood-cache.
Veja docs/WASM.md para detalhes, requisitos e limitações.

## v0.7.0 — Multi-Agent Orchestration

Seis papéis sequenciais no mesmo modelo Ollama local: planner, blood_dev, qa,
security, reviewer e supervisor. Cada etapa recebe contexto e trechos das propostas anteriores.
Não há ferramentas, execução de código, edição automática ou aprovação autônoma.

```powershell
py -3 -m aegiscode orchestrate roles
py -3 -m aegiscode orchestrate start --model qwen2.5:3b --task "Revise a funcao somar" --project aegis_math --source main.blood
py -3 -m aegiscode orchestrate history
py -3 -m aegiscode orchestrate show 1
py -3 -m aegiscode orchestrate audit 1
```

Substitua 1 pelo ID retornado. O resultado esperado ao terminar é PENDING_REVIEW,
não aprovação técnica. Continue um checkpoint pausado com `orchestrate resume ID`,
opcionalmente --one-step; recupere RUNNING abandonado somente após verificar que
o processo anterior parou, com `orchestrate recover ID --confirm-stopped`.
A revisão humana é registrada com `orchestrate approve ID` ou `orchestrate reject ID`.
Se respostas forem truncadas, a aprovação exige --acknowledge-partial.
A reserva de tokens limita a soma de quotas de saída solicitadas, não o total
de tokens de entrada/saída nem recursos efetivamente utilizados pelo runtime.
Veja docs/MULTI_AGENT.md.


## v0.8.0 — Agent Observability, Evaluation & Governance
As investigações da v0.7.0 são lidas diretamente do SQLite, sem migração ou alteração.
O painel apresenta latência, P95, tokens reportados, duplicidade e gate estrutural
para as últimas 100 investigações verificadas. O registry lista seis papéis fixos.
A avaliação não verifica correção semântica; não é uma autorização de execução.

```powershell
py -3 -m aegiscode observe registry
py -3 -m aegiscode observe summary
py -3 -m aegiscode observe trace 1
py -3 -m aegiscode observe evaluate 1
py -3 -m aegiscode observe gate 1
py -3 -m aegiscode serve --port 8766
```
A decisão continua humana; a opção `orchestrate approve 1 --require-quality`
exige gate estrutural aprovado além da revisão. O gate retorna código 1 quando
reprova. Consulte [OBSERVABILITY.md](docs/OBSERVABILITY.md) para uso de Prometheus,
dashboard Grafana e exportação OTLP de traces reconstruídos.

## v0.9.0 — RAG & Knowledge Engineering
Base local revisada, BM25 textual e busca híbrida BM25/cosseno opcional com Ollama.
SQLite armazena o índice e os snapshots de evidência por agente. Nenhuma
chamada de modelo é necessária para o modo textual. Índice limitado a 200 trechos.
```powershell
py -3 -m aegiscode rag index --confirm-reviewed
py -3 -m aegiscode rag search --query "capacidades Blood"
py -3 -m aegiscode rag evaluate --lexical
py -3 -m aegiscode orchestrate create --rag --task "Revise os testes Blood"
```
A opção create não aciona geração; resume ID executa as etapas.
Veja [RAG.md](docs/RAG.md) para modelo de embeddings, governança e limites.

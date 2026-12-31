# Agent Observability, Evaluation & Governance (v0.8.0)

## Objetivos e fronteiras

- Registry estático de seis especialistas e respectivos entregáveis exclusivos.
- Análise sem novas chamadas ao Ollama, inclusive de missões v0.7.0.
- Histórico de tentativas, inclusive pausas e recuperações, derivado das datas dos
  eventos auditados de SQLite. A duração reportada da etapa é a medida monotônica
  existente; a diferença das datas de auditoria inclui overhead e pode divergir.
- A cadeia SHA-256 verifica consistência, não autentica o proprietário do banco.
- Não exporta conteúdo de prompts, respostas, tarefas, fonte ou erros para métricas
  e traces. Os endpoints existentes de revisão continuam permitindo ler propostas
  na máquina local. Não é RBAC, autenticação ou isolamento contra usuários locais.
- Não altera o esquema nem recalcula hashes dos registros antigos.
- Papéis sequenciais no mesmo modelo; instruções mais específicas podem reduzir
  repetições, não garantem independência.

## Comandos

```powershell
py -3 -m aegiscode observe registry
py -3 -m aegiscode observe summary --limit 100
py -3 -m aegiscode observe trace 1
py -3 -m aegiscode observe evaluate 1
py -3 -m aegiscode observe gate 1
```

A avaliação estrutural falha se etapas incompletas, respostas duplicadas (normalização
Unicode NFKC, espaços e maiúsculas), resposta truncada ou contagens de tokens ausentes.
Zero tokens reportados não significa ausência de contagem. Não verifica semântica,
correção matemática, validade Blood, alucinação ou segurança do código. Similaridade
semântica não é medida. A aprovação normal permanece compatível com 0.7.0; para
exigir a avaliação estrutural na transação de aprovação (sem alterar a proposta):

```powershell
py -3 -m aegiscode orchestrate approve 1 --require-quality --note "Revisao humana concluida"
```

O comando falha se o gate não passar; não muda o estado. Uma rejeição é definitiva;
sugira nova investigação quando houver problemas. Cuidado: não aprove só por passar
no gate. A política é estática e versionada (quality-v1), não uma política configurável
por usuário ou autorização de execução. Para a primeira missão conhecida com
Security, Reviewer e Supervisor iguais, espera-se dois achados DUPLICATE e FAIL.
O comando evaluate é diagnóstico (exit 0); gate retorna exit 1 se FAIL.

## Dashboard e Prometheus

Pare o servidor antigo com Ctrl+C no terminal que o iniciou e abra:

```powershell
py -3 -m aegiscode serve --port 8766
Invoke-RestMethod http://127.0.0.1:8766/api/observability
```

O segundo comando deve rodar em outro terminal. Acesse http://127.0.0.1:8766.
Temas existentes Light/Moderate/Dark preservados. Métricas em /metrics.
Janela deslizante de até 100 registros recentes, gauges (não contadores cumulativos).
Registros com auditoria inválida são contados separadamente e excluídos das métricas.
P95 usa nearest rank das durações de etapas concluídas; se não há amostra,
latência é omitida e a UI exibe travessão. Tokens reportados só contabilizam
etapas concluídas que informaram uso; tentativas malsucedidas ainda reservam
orçamento, mas não há contagem real delas. Não use métricas como faturamento.

Opcional: instale Prometheus pela distribuição oficial em seu Windows.
Execute o binário nativo com o arquivo incluído e API somente loopback:

```powershell
prometheus.exe --config.file=observability/prometheus.yml --web.listen-address=127.0.0.1:9090
```

O alvo é 127.0.0.1:8766; ajuste o config se escolher outra porta.
No Grafana local, configure fonte Prometheus http://127.0.0.1:9090 e importe
observability/grafana/aegiscode-dashboard.json, selecionando a fonte.
Não exponha serviços à rede. Configuração pressupõe serviços nativos na mesma
máquina, não containers com localhost separado. Não instala serviços automaticamente.

## OpenTelemetry (replay auditado, não SDK em tempo real)

```powershell
py -3 -m aegiscode observe otlp 1
```

Gera payload OTLP/JSON com trace e spans a partir dos eventos armazenados.
Spans de tentativa fechada, incluindo erro/recuperação, e raiz agregada usam IDs
determinísticos. Não inclui chamadas ainda ativas. Timestamps representam eventos
de auditoria, não instrumentação distribuída de runtime. Reexportar pode duplicar
os registros no backend; o cliente não mantém recibo de exportação.

Para enviar opcionalmente, inicialize o OpenTelemetry Collector nativo com o
arquivo observability/otel-collector.yml (receiver HTTP em 127.0.0.1:4318,
exporter debug). Exemplo com o binário oficial disponível no PATH:

```powershell
otelcol.exe --config=observability/otel-collector.yml
py -3 -m aegiscode observe otlp 1 --send
```

Execute a segunda linha em outro terminal. Verifique o console do collector.
O envio explícito aceita somente endpoint local fixo, sem proxy nem redirects,
e verifica resposta parcial rejeitada. O exporter debug não armazena traces;
integrações com Tempo/Jaeger são futuras. Não há envio automático nem SDK
instrumentado. Não instale serviços ou abra portas automaticamente.

## Validação e laboratório Blood

```powershell
pwsh -File .\Test-AegisCode.ps1 -Observability
cd aegis_observability
blood check
blood test
blood run
```

O laboratório Blood modela o gate estrutural e inclui 6 testes didáticos.
O instalador valida Python; compiler, Ollama, Collector, Prometheus e Grafana
requerem validação no destino. Test-AegisCode.ps1 -Blood roda todos os labs Blood.
A configuração Grafana/Prometheus e o formato OTLP são opcionais e não exigem
dependências Python externas.

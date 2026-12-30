# AegisCode Lab v0.1.1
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
Blood é pré-alfa. A integração real depende da instalação local e deve ser validada no seu ambiente. Não há IA generativa ou execução autônoma nesta versão.

## Testes
```powershell
py -3 -m unittest discover -s tests -v
```
Os testes do adaptador usam mocks; não substituem teste com o compilador real.

## Roadmap
- 0.2: biblioteca de exemplos compilados, matrizes de compatibilidade, documentação de effects.
- 0.3: integração opcional com modelos locais, aprovação humana e registro de propostas.
- 0.4: isolamento de processos com mecanismo real de sandbox e limites de recursos.
- 0.5: integração CI, comparação de linguagens e relatórios de benchmarks reproduzíveis.

## Correções da versão 0.1.1
- Fechamento explícito de todas as conexões SQLite após transações, incluindo exceções. Evita bloqueio de arquivos temporários no Windows.
- Teste de regressão verifica cada conexão fechada e a remoção do banco temporário.

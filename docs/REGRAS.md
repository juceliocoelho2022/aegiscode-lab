# Regras de negócio
1. Operações CLI permitidas: version, check, test e run (somente com --trusted).
2. A pasta do projeto precisa existir. Apenas projetos confiáveis.
3. Nenhum endpoint web executa comandos.
4. PASS somente quando o retorno do compilador é zero. FAIL indica retorno não zero.
5. UNAVAILABLE, ERROR e TIMEOUT são condições distintas e nunca PASS.
6. A política simulada nega qualquer capacidade conhecida fora do perfil escolhido.
7. Capacidades e perfis desconhecidos são erros na CLI; a interface oferece opções válidas.
8. O histórico registra data UTC, pasta, comando, resultado, código de saída, duração e saída.
9. A proteção de execução de código não faz parte da v0.2.0.

## DER
```mermaid
erDiagram
  RUNS {
    integer id PK
    text created
    text command
    text project
    text status
    integer exit_code
    integer duration_ms
    text output
  }
```

## Fluxo de validação
CLI -> valida parâmetros -> chama Blood local -> interpreta resultado -> grava SQLite -> dashboard consulta histórico.

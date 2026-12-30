# Agent Engineering — regras de negócio

1. Apenas endpoint Ollama loopback fixo, sem redirecionamentos ou proxy HTTP.
2. Somente modelo listado em /api/tags e identificador válido; nomes cloud são rejeitados.
3. Mensagens do compilador e arquivos são delimitados como dados não confiáveis.
4. Modelo gera texto, sem ferramentas; respostas com tool_calls são rejeitadas.
5. Toda proposta válida nasce PENDING. Decisão humana é terminal e irreversível pelo CLI, sem execução associada.
6. Hash SHA-256 da resposta verifica consistência antes de aprovar; não constitui assinatura.
7. Histórico fica em SQLite local. Não publicar banco e não incluir segredos.
8. UI permanece somente leitura, com histórico e revisão textual.
9. O exercício aegis_policy não participa da autorização de segurança do runtime.
10. O teste real do modelo é opcional e não faz download de modelos, nem altera código.

## DER

```mermaid
erDiagram
  AGENT_PROPOSALS {
    int id PK
    text created
    text mode
    text model
    text task
    text context_sha256
    text response
    text response_sha256
    text status
    text decided_at
  }
```
A tabela runs existente continua independente.

# RAG & Knowledge Engineering — 0.9.0

## Base de conhecimento local

Os três arquivos próprios em knowledge/ são exemplos didáticos baseados nos
programas do projeto, não um manual oficial completo. Consulte o compilador
Blood instalado para recursos avançados.

```powershell
py -3 -m aegiscode rag index --confirm-reviewed
py -3 -m aegiscode rag status
py -3 -m aegiscode rag search --query "needs fails capacidades" --top-k 3
py -3 -m aegiscode rag evaluate --lexical
```

A opção --confirm-reviewed é obrigatória: não indexe segredos, credenciais,
dados pessoais ou documentos que não tenha autorização de processar.
Um novo index substitui atomicamente o anterior; não é incremental.
A base anterior permanece se a construção falhar antes de gravar.
Escolha explicitamente arquivos relativos ao workspace, usando /:

```powershell
py -3 -m aegiscode rag index --confirm-reviewed --file knowledge/blood-basics.md --file knowledge/quality.md --file knowledge/security.md --file aegis_math/main.blood --file docs/REGRAS.md
```

Aceita .md, .txt, .blood e .py em UTF-8, até 20 arquivos, 64 KiB cada e 200
trechos de 750 caracteres com sobreposição de 100. Não faz crawler,
não lê recursivamente, não aceita caminhos absolutos, ocultos, traversal
ou links detectáveis. O filtro de nomes sensíveis é apenas preventivo,
não é DLP nem sandbox ou proteção contra alterações concorrentes nos arquivos.
O arquivo SQLite fica no perfil do usuário por padrão; contém texto e vetores
em claro. Não envie o banco ao GitHub. SHA-256 detecta inconsistências do
índice, não é assinatura e não protege contra o proprietário do banco.

## Busca híbrida opcional

Use um modelo de embeddings instalado no Ollama. Exemplo para o modelo
all-minilm:33m, se estiver na sua lista e aceitar /api/embed:

```powershell
ollama list
py -3 -m aegiscode rag index --confirm-reviewed --embedding-model all-minilm:33m
py -3 -m aegiscode rag search --query "Como declarar efeitos de uma funcao?"
py -3 -m aegiscode rag evaluate
```

Ollama local em 127.0.0.1:11434 /api/embed, sem proxy, redirects ou modelo
cloud. O índice fixa o digest informado pela lista local; mudança de digest
requer reindexação. Não há download automático ou envio a serviços externos.
Os vetores normalizados ficam em SQLite, sem ChromaDB ou servidor vetorial;
a busca é exata por cosseno e adequada a uma base pequena.
BM25 e cosseno são combinados por Reciprocal Rank Fusion (k=60).
Cosseno positivo não garante relevância. O modo --lexical ignora vetores
explicitamente; erros de embedding não provocam fallback silencioso.
O benchmark didático mede hit rate e MRR de 3 consultas conhecidas contra
as fontes padrão. Não mede cobertura ou qualidade semântica geral; corpus
customizado sem as fontes padrão pode reprovar. Exit 1 se hit rate < 1.

## Integração multiagente

```powershell
py -3 -m aegiscode orchestrate create --rag --rag-lexical --task "Revise as funcoes matematicas Blood e indique testes" --project aegis_math --source main.blood
py -3 -m aegiscode orchestrate show 2
py -3 -m aegiscode orchestrate resume 2 --one-step
```

Use o ID realmente retornado (2 é exemplo). Sem --rag-lexical, um índice vetorial
usa recuperação híbrida. Create faz busca por papel, até 2 trechos de 500
caracteres cada, com consulta composta pela tarefa e dicas do papel. As seis
buscas ocorrem antes da criação da missão; a consulta não usa respostas futuras.
Os trechos, hashes e revisão ficam fixos na missão, mesmo se a base mudar.
O hash do trecho completo difere do hash do excerto enviado se truncado.
O prompt reduz contexto de fonte para 1500 caracteres e propostas anteriores
para 350 caracteres cada em modo RAG; limite por caracteres não é garantia de
limite de tokens. Sem RAG, fluxo anterior preservado. Se fontes insuficientes,
o agente deve declarar incerteza. As referências [K...] são IDs locais; não
confunda com referências oficiais. Verifique fonte, linhas e conteúdo original.
A detecção de citações só compara IDs com formato exato [K + 16 hex minúsculos].
Não verifica se a afirmação é sustentada; prompt injection ainda é possível.
O sistema não executa a saída dos agentes.

```powershell
py -3 -m aegiscode observe trace 2
py -3 -m aegiscode orchestrate show 2
py -3 -m aegiscode orchestrate approve 2 --require-quality --require-citations --note "Revisao humana"
```

Os gates são opcionais, preservam compatibilidade de aprovação manual.
O gate de citações requer ao menos uma fonte recuperada e citada por etapa
e nenhuma referência desconhecida reconhecida. Não aprova automaticamente.
A telemetria registra latência de recuperação agregada e tokens de embeddings
reportados à parte das reservas de saída do modelo gerador. Contagens ausentes
não são estimadas. Métricas de geração da v0.8.0 são preservadas.

## Dashboard e validação

```powershell
pwsh -File .\Test-AegisCode.ps1 -Rag
py -3 -m aegiscode serve --port 8766
```

O smoke usa uma base temporária separada. A UI consulta o status e permite
pesquisa lexical local de conteúdo indexado; não chama o modelo pela UI.
Endpoints /api/rag e /api/rag/search, mantendo o servidor loopback.
A base não tem autenticação ou RBAC de produção. Não exponha à rede.
O laboratório aegis_rag possui 6 testes didáticos sobre referências.
Não é o mecanismo real de busca, que está implementado em Python.
Validação real de Ollama, Blood e PowerShell deve ser realizada no destino.

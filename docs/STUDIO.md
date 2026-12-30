# Blood Compiler Studio v0.2.0

## Regras
- Workspace é um diretório escolhido pelo usuário; somente projetos de primeiro nível com package.blood são inventariados.
- O painel faz GET de fontes .blood de primeiro nível, até 256 KiB. Bloqueia travessia de diretórios, links simbólicos/junctions detectáveis, hosts e origens externas. Não executa comandos nem altera os arquivos.
- O editor oferece download do texto; o usuário salva seu arquivo no projeto. A coloração é heurística, não um parser Blood.
- CLI suporta doctor, projects, new, version, check, test, run --trusted e export.
- Run exige confirmação CLI explícita. Check/test podem executar código por meio do compilador; use apenas projetos confiáveis.
- Nenhum instalador baixa dependências ou executa código Blood automaticamente.
- SQLite mantém o histórico existente; não há migração destrutiva.
- O módulo aegis_math foi validado pelo usuário em Blood 0.0.26. O novo aegis_algorithms deve ser compilado localmente; não apresentamos mocks como resultados reais.

## Aula 02 — Comparações e condições
Abra aegis_algorithms/main.blood. As funções maior e menor comparam dois i64; o ramo if seleciona um deles.
area_retangulo multiplica dois valores inteiros (domínio didático: dimensões não negativas e valores sem overflow).
Os testes abrangem ordem crescente, decrescente, números negativos, empate e caso zero.
Desafio: implementar perimetro_retangulo, criar testes para 8x5 e zero.
Execute o Quality Gate local do README.

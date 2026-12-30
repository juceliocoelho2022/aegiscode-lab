# WebAssembly Engineering v0.6.0 — experimental

## Preparação
- Blood v0.0.26; clang, wasm-ld e Node.js no PATH. No Windows:
  `$env:Path = "C:\Program Files\LLVM\bin;" + $env:Path`.
- Diagnóstico: `py -3 -m aegiscode wasm doctor`. Instale Node.js por https://nodejs.org/ se ausente.
- O comando usa o alvo freestanding e cdylib. Consulte
  https://github.com/anomalyco/blood/blob/dev/docs/guide/ffi.md
  e https://github.com/anomalyco/blood/blob/dev/docs/targets.md.
  A documentação dev pode evoluir; valide a disponibilidade dos argumentos em `blood build --help`.

## Operação

`py -3 -m aegiscode wasm validate --trusted --timeout 180`

Snapshot limitado apenas às fontes .blood do laboratório aegis_wasm, SHA-256 determinístico,
cópia temporária, cache fora da cópia, BLOOD_OFFLINE=1. Executa check, test,
build do target wasm32-unknown-unknown (cdylib) e Node.js. Valida cabeçalho,
limite de 4 MiB, compilação real pelo WebAssembly runtime, zero imports, export aegis_score,
seis vetores conhecidos e checksum de 100 mil chamadas. Artefato é salvo em
wasm_out/<id-aleatorio>/aegis_wasm.wasm somente após todas as etapas selecionadas passarem.
A execução é recusada sem --trusted. Ausência de toolchain não é PASS.

`py -3 -m aegiscode wasm validate --trusted --compare --timeout 180`

Além do fluxo anterior, compila o mesmo snapshot como biblioteca nativa (cdylib),
e executa a mesma ABI e workload via ctypes em subprocesso Python. Compara resultados,
não declara que a linguagem ou o runtime é mais rápido: timings incluem loop,
marshalling e overhead JS→WASM ou Python→C, JIT, aquecimento e ruído do SO.
Três amostras e mediana; tempos de build e carga são separados. Sem comparação,
o relatório native não existe. Sem sucesso das etapas não há artefato novo publicado.

## Browser
Abra http://127.0.0.1:8765/wasm-lab pelo servidor local. Selecione o artefato local
e confirme que confia na sua origem. O Worker valida os mesmos vetores e calcula
as métricas, sem upload. Timeout de 15s ou cancelamento termina o Worker.
Resultados browser são locais, não gravados no banco; o histórico CLI é persistido.
Arquivos não são executados automaticamente nem servidos pela API.

## Limitações de segurança e auditoria
O build usa Blood nativo e a comparação usa biblioteca nativa: não é sandbox de segurança.
Execute somente fontes e artefatos confiáveis, mesmo sem imports WASM; um módulo
pode consumir memória ou CPU. Timeout não garante limite de memória nem encerramento de
descendentes. BLOOD_OFFLINE é uma opção do compilador, não um bloqueio de rede do SO.
O hash verifica bytes, não autentica autoria e não protege o SQLite contra alteração.
wasm_runs(id PK,payload JSON) mantém histórico CLI; os dados e arquivos são locais.
O servidor segue somente leitura, host/origin verificados e sem execução via API.
O pipeline Docker v0.5 permanece independente; a correção de cache muda apenas
BLOOD_CACHE_DIR para /tmp/blood-cache, preservando o isolamento.

## Validação
Os testes Python usam mocks do compilador, além de fixture WASM original mínima
para três testes reais Node: ABI válida, matemática incorreta e import rejeitado.
Uma fixture C original verifica também o runner ctypes em Linux com GCC.
A fixture não é produzida pelo compilador Blood nem distribuída como artefato Blood.
O build real e a comparação cdylib exigem toolchain local; workflow manual no GitHub
Actions prepara a release oficial com SHA-256 fixado. A execução no navegador
precisa de teste manual no browser do usuário. Nenhum benchmark de Blood é publicado
antes da validação real.

# Regras de qualidade e testes
Planejamento deve definir requisitos e critérios de aceitação verificáveis.
QA deve propor testes assert, valores de fronteira, zero, sinais, entrada e saída esperada.
Exemplo próprio: test "soma positiva" { assert somar(10, 20) == 30 }
Avalie overflow de i64 conforme comportamento documentado do compilador; não presuma.
O quality gate estrutural da plataforma detecta duplicidade de texto, truncamento e ausência de métricas.
Passar no gate não demonstra correção matemática nem validação semântica.
Revisão humana deve verificar evidências, executar testes e registrar limitações.

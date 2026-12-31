# Blood — fundamentos observados no AegisCode Lab
Versão experimental 0.0.26. Exemplos didáticos próprios, não documentação oficial.
Uma função pura pode declarar parâmetros i64 e retornar i64. Exemplo:
pub fn somar(a: i64, b: i64) -> i64 { a + b }
Funções que usam recursos precisam declarar capacidades. Em nossos exemplos de terminal,
main declara needs { std.sys.Stdio } fails { std.sys.IoError } e escreve com
std.sys.Stdio.write_out("Ola\n")?. Consulte manual do compilador instalado para
tipos e efeitos adicionais. Não invente APIs. Execute blood check, blood test e
blood run apenas quando o projeto local for confiável.

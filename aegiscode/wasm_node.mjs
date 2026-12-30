import {readFile,stat} from 'node:fs/promises';
import {evaluateWasm} from './wasm_runtime.mjs';
try {
  const path=process.argv[2];
  if(!path || (await stat(path)).size>4*1024*1024)throw Error('Arquivo inválido ou muito grande.');
  const result=await evaluateWasm(await readFile(path));
  console.log(JSON.stringify({...result,runtime:process.version}));
} catch(error) {
  console.error(String(error.message||error));process.exitCode=1;
}

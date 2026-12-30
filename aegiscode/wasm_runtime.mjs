export const vectors = [[7,9,30],[0,0,0],[-8,5,-19],[-6,-7,-25],[1000,1000,4000],[3,-9,0]];
export const iterations = 100000;
export function expectedChecksum() {
  let sum=0;
  for(let i=0;i<iterations;i++)sum+=3*(i%1001-500)+(i%97-48);
  return sum;
}
export async function evaluateWasm(bytes) {
  if(bytes.byteLength<8 || bytes.byteLength>4*1024*1024)throw Error('Artefato fora do limite de 4 MiB.');
  const start=performance.now();
  const mod=await WebAssembly.compile(bytes);
  const compile_ms=performance.now()-start;
  const imports=WebAssembly.Module.imports(mod);
  if(imports.length)throw Error('Módulo possui imports de host: recusado.');
  const exports=WebAssembly.Module.exports(mod);
  if(!exports.some(e=>e.kind==='function'&&e.name==='aegis_score'))throw Error('Export aegis_score ausente.');
  const instantiateStart=performance.now();
  const instance=await WebAssembly.instantiate(mod,{});
  const e=instance.exports;
  if(typeof e.__wasm_call_ctors==='function')e.__wasm_call_ctors();
  const instantiate_ms=performance.now()-instantiateStart;
  const cases=vectors.map(([a,b,expected])=>({a,b,expected,actual:e.aegis_score(a,b)}));
  if(cases.some(c=>c.actual!==c.expected))throw Error('Resultado divergente nos vetores ABI.');
  for(let i=0;i<1000;i++)e.aegis_score(i%1001-500,i%97-48);
  const samples=[];
  let checksum=0;
  for(let repeat=0;repeat<3;repeat++){
    let sum=0;
    const t=performance.now();
    for(let i=0;i<iterations;i++)sum+=e.aegis_score(i%1001-500,i%97-48);
    samples.push(performance.now()-t);
    if(sum!==expectedChecksum())throw Error('Checksum do benchmark divergente.');
    checksum=sum;
  }
  return {status:'PASS',imports:[],exports:exports.map(e=>e.name),cases,iterations,checksum,
    compile_ms,instantiate_ms,samples_ms:samples,median_ms:[...samples].sort((a,b)=>a-b)[1]};
}

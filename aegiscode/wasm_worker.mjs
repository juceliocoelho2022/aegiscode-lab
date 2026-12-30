import {evaluateWasm} from './wasm_runtime.mjs';
self.onmessage=async event=>{
  try{self.postMessage(await evaluateWasm(event.data));}
  catch(error){self.postMessage({status:'FAIL',error:String(error.message||error)});}
};

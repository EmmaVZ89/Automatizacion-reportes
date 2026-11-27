const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('app/web/app.js','utf8');
const start=source.indexOf('  const etiquetaDatoCopiable ='),end=source.indexOf('  // Fin del comprobante copiable',start);
let copiado,detenido=false,aviso;
const ctx={el:(tag,attrs,...children)=>({tag,attrs,children}),btn:(texto,action,clase,attrs)=>({action,attrs,texto}),navigator:{clipboard:{writeText:async t=>{copiado=t;}}},aviso:t=>{aviso=t;}};
vm.createContext(ctx);vm.runInContext(source.slice(start,end),ctx);
(async()=>{
 for(const nombre of ['Razon social','RazonSocial','Razón Social','Empresa']) assert.equal(vm.runInContext('etiquetaDatoCopiable('+JSON.stringify(nombre)+')',ctx),'Nombre del socio');
 assert.equal(vm.runInContext("etiquetaDatoCopiable('CUIT')",ctx),'CUIT');
 const n=ctx.comprobanteCopiable('SR-0000123');
 await n.children[1].action({stopPropagation(){detenido=true;}});
 assert.equal(copiado,'SR-0000123');assert.ok(detenido);assert.equal(aviso,'Comprobante copiado.');
 assert.equal(n.children[1].texto,'');assert.equal(ctx.comprobanteCopiable(''),'');
 for(const [valor,etiqueta] of [['003012345678','CUIT'],['Socio & Compañía S.A.','Nombre del socio']]) {
   const celda=ctx.comprobanteCopiable(valor,etiqueta);
   await celda.children[1].action({stopPropagation(){}});
   assert.equal(copiado,valor);assert.equal(celda.children[1].attrs.title,'Copiar '+etiqueta);
   assert.equal(aviso,etiqueta+' copiado.');assert.equal(celda.children[1].texto,'');
 }
 console.log('OK: copia exacta del comprobante sin propagar la selección de fila.');
})().catch(e=>{console.error(e);process.exitCode=1;});

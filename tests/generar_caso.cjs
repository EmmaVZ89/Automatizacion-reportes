const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('app/web/app.js','utf8');
const start=source.indexOf('  function generarCaso(w, info) {');
const end=source.indexOf('  async function registrarCasoResultado',start);
let entrada,peticion;const modal={open:true,close(){this.open=false;}};
const context={
 el:()=>entrada={files:[{name:'analizado.xlsx',size:10}],addEventListener(event,fn){this.cambio=fn;},click(){this.tarea=this.cambio();}},
 FileReader:class{readAsDataURL(){this.result='data:application/octet-stream;base64,YXJjaGl2bw==';queueMicrotask(()=>this.onload());}},
 tareas:{correr:async(op,fn)=>fn()},api:async(metodo,ruta,body)=>{peticion={metodo,ruta,body};return{id:'nuevo-caso'};},
 aviso(){},avisarError(err){throw err;},location:{hash:''},$:()=>modal,
};
vm.createContext(context);vm.runInContext(source.slice(start,end),context);
context.solicitudCaso=(ruta,body)=>context.api('POST',ruta,body);
(async()=>{
 context.generarCaso({e:{id:'ejemplo'},tabla:'datos_anio',grilla:{seleccion:new Set([4,8])}},{tabla:'datos_anio'});
 await entrada.tarea;
 assert.equal(peticion.ruta,'/api/casos/generar');
 assert.equal(peticion.body.origen.tabla,'datos_anio');
 assert.deepEqual(Array.from(peticion.body.origen.filas),[4,8]);
 assert.equal(peticion.body.archivo.nombre,'analizado.xlsx');
 assert.equal(context.location.hash,'#/casos/nuevo-caso');
 assert.equal(modal.open,false,'La exportación debe cerrarse para ver el caso generado');
 context.generarCaso({e:{id:'ejemplo'},tabla:'netos_mora',grilla:{seleccion:new Set([4])}},{tabla:'datos_anio'});
 await entrada.tarea;
 assert.equal(peticion.body.origen.filas.length,0,'No arrastrar filas de otro control');
 console.log('OK: archivo analizado, resultado elegido, filas, guardado automático y apertura del caso.');
})().catch(e=>{console.error(e);process.exitCode=1;});

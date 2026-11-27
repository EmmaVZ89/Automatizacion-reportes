const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('app/web/app.js','utf8');
const start=source.indexOf('  function celdaObservacion('),end=source.indexOf('  // Fin de la observación en línea',start);
assert.ok(start>=0&&end>start,'Debe existir un editor de observaciones reutilizable en la fila');
class Nodo{
 constructor(tag,attrs={},children=[]){this.tag=tag;this.attrs=attrs;Object.assign(this,attrs);this.children=children.flat().filter(c=>c!=null);this.events={};this.value=attrs.value||'';this.classList={add(){},remove(){}};}
 append(...children){this.children.push(...children.flat().filter(c=>c!=null));}
 appendChild(child){this.children.push(child);return child;}
 addEventListener(name,fn){this.events[name]=fn;}
 focus(){this.focused=true;}
 setSelectionRange(){}
 scrollIntoView(){}
}
const el=(tag,attrs,...children)=>new Nodo(tag,attrs||{},children);
const context={el,limpiar:n=>{n.children=[];},btn:(text,fn,clase,attrs={})=>el('button',{...attrs,onclick:fn},text),icono:()=>el('svg'),aviso(){},avisarError(){}};
vm.createContext(context);vm.runInContext(source.slice(start,end),context);
const nodos=n=>[n,...(n.children||[]).filter(x=>typeof x==='object').flatMap(nodos)];
const buscar=(n,tag,text)=>nodos(n).find(x=>x.tag===tag&&(text==null||x.children.includes(text)||(x.aria||'').startsWith(text+' mi observación')));
const click=async n=>n.onclick?.({stopPropagation(){},target:n});
(async()=>{
 const fila={_fila:4,_obs:'Texto anterior',_estado:'omitida'};let guardado,fallar=false;
 const celda=context.celdaObservacion(fila,async texto=>{if(fallar)throw Error('No se pudo guardar');guardado=texto;});
 await click(buscar(celda,'button','Editar'));
 let entrada=buscar(celda,'textarea');assert.equal(entrada.value,'Texto anterior');
 entrada.value='Texto corregido';await click(buscar(celda,'button','Guardar'));
 assert.equal(guardado,'Texto corregido');assert.equal(fila._obs,'Texto corregido');assert.equal(fila._estado,'omitida');
 await click(buscar(celda,'button','Editar'));entrada=buscar(celda,'textarea');entrada.value='Descartar';
 await click(buscar(celda,'button','Cancelar'));assert.equal(fila._obs,'Texto corregido');
 await click(buscar(celda,'button','Editar'));entrada=buscar(celda,'textarea');entrada.value='Conservar borrador';fallar=true;
 await click(buscar(celda,'button','Guardar'));assert.equal(buscar(celda,'textarea').value,'Conservar borrador');assert.equal(fila._obs,'Texto corregido');
 fallar=false;entrada.value='';await click(buscar(celda,'button','Guardar'));assert.equal(fila._obs,'');assert.equal(guardado,'');
 await click(buscar(celda,'button','Agregar'));entrada=buscar(celda,'textarea');entrada.value='Desde el teclado';
 await entrada.events.keydown({key:'Enter',shiftKey:false,preventDefault(){},stopPropagation(){}});
 assert.equal(fila._obs,'Desde el teclado');
 console.log('OK: editar en la fila, guardar, cancelar, borrar, teclado y conservar el borrador si falla el guardado.');
})().catch(e=>{console.error(e);process.exitCode=1;});

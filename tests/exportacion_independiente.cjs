// Prueba del formulario real con respuestas simuladas, sin abrir navegador ni usar datos reales.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync('app/web/app.js','utf8');
const start = source.indexOf('  async function pasoExportar(');
const end = source.indexOf('  // El cierre completo en un archivo',start);
class Nodo {
  constructor(tag,attrs,children){this.tag=tag;this.attrs=attrs||{};this.children=[];this.classList={add(){},remove(){},toggle(){}};this.append(...children);}
  append(...items){this.children.push(...items.flat(Infinity).filter(x=>x!==null&&x!==undefined));}
  appendChild(item){this.append(item);return item;}
  addEventListener(){}
  querySelectorAll(){return [];}
}
const el=(tag,attrs,...children)=>new Nodo(tag,attrs,children);
const nodes=n=>[n,...n.children.filter(c=>c instanceof Nodo).flatMap(nodes)];
const text=n=>typeof n==='string'?n:n instanceof Nodo?n.children.map(text).join(' '):'';
const downloaded=[],opened=[],requests=[],generados=[];
const tables=[{tabla:'netos_mora',titulo:'Mora',hoja:'MORA',columnas:['Importe','CUIT'],filas:12,principal:true,revisable:true},
 {tabla:'datos_anio',titulo:'Datos obligatorios',hoja:'Año en curso',columnas:['Concepto','CUIT'],filas:8,revisable:true}];
const context={URLSearchParams,Set,Map,console,encodeURIComponent,
 generarCaso:(w,info)=>generados.push(info.tabla),
 el,icono:()=>el('i'),n:String,limpiar:n=>{n.children=[];return n;},
 btn:(label,onclick,cls,opts)=>el('button',{onclick},label),intro:(i,t)=>el('p',null,t),
 api:async(method,url)=>{requests.push(url);return url.endsWith('/tablas')?{tablas:tables.map(x=>({...x}))}:{total:8};},
 vistaColumnas:(w,t)=>({visibles:t.columnas.slice(0,1)}),
 descargar:async url=>downloaded.push(url),avisarError:e=>{throw e;},
 window:{open:url=>opened.push(url)},
};
vm.createContext(context);vm.runInContext(source.slice(start,end),context);
(async()=>{
 const w={e:{id:'prueba',reporte:'controles_sga'},reporte:{nombre:'Controles SGA'},cierre:{periodo:'2026-11'}};
 const root=el('div');
 await context.pasoExportar(root,w,{tabla:'datos_anio',consulta:new URLSearchParams({filtro:'Empresa de prueba',estado:'revisada',filtros:'{"CUIT":["001"]}'})});
 await Promise.resolve();
 assert(!text(root).includes('Pedido de corrección de Mora'));
 await nodes(root).find(n=>text(n)==='Generar caso'&&n.tag==='button').attrs.onclick();
 assert.equal(generados.at(-1),'datos_anio');
 assert(!nodes(root).some(n=>n.tag==='select'),'No debe permitir elegir otra tabla');
 await nodes(root).find(n=>text(n)==='Descargar Excel'&&n.tag==='button').attrs.onclick();
 let q=new URL(downloaded.at(-1),'http://prueba').searchParams;
 assert.equal(q.get('tabla'),'datos_anio');assert.equal(q.get('filtro'),'Empresa de prueba');assert.equal(q.get('estados'),'revisada');
 assert.deepEqual(JSON.parse(q.get('columnas')),['Concepto']);
 nodes(root).find(n=>text(n)==='Exportar a PDF'&&n.tag==='button').attrs.onclick();
 q=new URL(opened.at(-1),'http://prueba').searchParams;assert.equal(q.get('tabla'),'datos_anio');assert.equal(q.get('formato'),'pdf');
 const radio=nodes(root).find(n=>n.tag==='input'&&n.attrs.name==='exp-filas'&&n.attrs.value==='todas');
 radio.attrs.onchange();await Promise.resolve();
 await nodes(root).find(n=>text(n)==='Descargar Excel'&&n.tag==='button').attrs.onclick();
 q=new URL(downloaded.at(-1),'http://prueba').searchParams;assert.equal(q.get('filtro'),null);assert.equal(q.get('tabla'),'datos_anio');
 await nodes(root).find(n=>text(n)==='Descargar resultado completo'&&n.tag==='button').attrs.onclick();
 assert(downloaded.at(-1).endsWith('/exportar?tabla=datos_anio'));
 const mora=el('div');await context.pasoExportar(mora,w,{tabla:'netos_mora',consulta:new URLSearchParams()});
 assert(text(mora).includes('Pedido de corrección de Mora'));
 await nodes(mora).find(n=>text(n)==='Descargar Excel'&&n.tag==='button').attrs.onclick();
 q=new URL(downloaded.at(-1),'http://prueba').searchParams;assert.equal(q.get('tabla'),'netos_mora');assert.equal(q.get('estados'),null);assert.equal(q.get('filtro'),null);
 console.log('OK: exportaciones independientes, filtros, revisión, columnas, PDF, tabla completa y pedido sólo en Mora.');
})().catch(e=>{console.error(e);process.exitCode=1;});

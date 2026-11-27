const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('app/web/app.js','utf8');
const a=source.indexOf('  const normalizarCaso ='),b=source.indexOf('  // Fin de las filas del historial de casos',a);
const ctx={ESTADOS_CASO:{borrador:'Borrador'},fechaCorta:v=>v||'',periodoLargo:v=>v};vm.createContext(ctx);vm.runInContext(source.slice(a,b),ctx);
const c={id:'caso1',numero:'20751',titulo:'Agregar Netos',estado:'borrador',detalle:'Pedido',origenes:[{periodo:'2026-11',titulo:'Netos'}],identificaciones:[{comprobante:'FC-01',cuit:'30-12345678-9',razonSocial:'Compañía Uno'},{comprobante:'FC-02',cuit:'20222222223',razonSocial:'Socio Dos'}]};
const rows=ctx.filasHistorialCasos([c]);assert.equal(rows.length,2);
for(const q of ['FC-01','30123456789','30-12345678-9','compania uno','#20751'])assert.ok(ctx.coincideHistorialCaso(rows[0],q,'',''));
assert.ok(!ctx.coincideHistorialCaso(rows[0],'','','',{comprobante:['FC-01'],cuit:['20222222223']}));
assert.ok(ctx.coincideHistorialCaso(rows[1],'','borrador','2026-11',{comprobante:['FC-02']}));
assert.ok(!ctx.coincideHistorialCaso(rows[1],'','borrador','2026-10'));
assert.equal(ctx.filasHistorialCasos([{...c,identificaciones:[]}]).length,1);
console.log('OK: búsqueda por comprobante, CUIT, socio y ticket; filtros combinados sin mezclar socios.');

const inicio=Date.now();const volumen=ctx.filasHistorialCasos(Array.from({length:25000},(_,i)=>({...c,id:String(i)})));
assert.equal(volumen.filter(f=>ctx.coincideHistorialCaso(f,'','','',{cuit:['20222222223']})).length,25000);
console.log('Historial: 50.000 registros sintéticos filtrados en '+((Date.now()-inicio)/1000).toFixed(2)+' s.');

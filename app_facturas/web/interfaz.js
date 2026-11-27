'use strict';
const $ = id => document.getElementById(id);
const campos = ['origen','sitio','biblioteca','destino','desde','hasta','concepto'];
const nombres = {preparando:'Preparando',corriendo:'Descargando',esperando:'Espera una acción tuya',cancelando:'Cancelando',cancelada:'Cancelada',terminada:'Terminada',error:'Con errores',interrumpida:'Interrumpida'};
let estado, proteccion='', paso=0, borrador=true, inicializado=false, cerrando=false;
let tabla='descarga', desde=0, total=0, consulta=0, ultimoHistorial='', buscando;

function el(tag, clase, texto) {
  const n=document.createElement(tag);
  if(clase)n.className=clase;
  if(texto!==undefined)n.textContent=texto;
  return n;
}
function icono(nombre) {
  const n=document.createElementNS('http://www.w3.org/2000/svg','svg');n.classList.add('i');
  const u=document.createElementNS(n.namespaceURI,'use');u.setAttribute('href','#i-'+nombre);n.append(u);return n;
}
function mostrar(id, visible) { $(id).classList.toggle('oculto',!visible); }
function aviso(error) {
  const n=el('div','aviso',error.message||String(error));$('avisos').replaceChildren(n);
  setTimeout(()=>n.remove(),6500);
}
async function api(ruta, cuerpo) {
  const opciones={};
  if(cuerpo!==undefined){opciones.method='POST';opciones.headers={'Content-Type':'application/json','X-Proteccion':proteccion};opciones.body=JSON.stringify(cuerpo);}
  const r=await fetch(ruta,opciones), valor=await r.json();
  if(!r.ok)throw Error(valor.error||'No se pudo completar esta acción.');
  return valor;
}
function accion(id, fn) {
  $(id).addEventListener('click',async e=>{e.preventDefault();try{await fn();}catch(error){aviso(error);}});
}
function enlace(tipo) {
  const p=new URLSearchParams({tipo});
  if(estado?.trabajo?.id)p.set('id',estado.trabajo.id);
  return '/api/archivo?'+p;
}
function menu(visible){mostrar('menu',visible);$('menu-boton').setAttribute('aria-expanded',String(visible));}
function aplicarTema(tema) {
  document.documentElement.dataset.tema=tema||'claro';
  const texto=tema==='oscuro'?'Cambiar a tema claro':'Cambiar a tema oscuro';
  $('tema').title=texto;$('tema').setAttribute('aria-label',texto);
  $('tema').querySelector('use').setAttribute('href',tema==='oscuro'?'#i-sol':'#i-luna');
}
function ir(numero) {
  paso=numero;menu(false);
  mostrar('inicio',numero===0);mostrar('asistente',numero>0);
  for(let i=1;i<=5;i++)mostrar('paso-'+i,numero===i);
  const maximo=borrador?2:estado?.activo?3:estado?.trabajo?5:2;
  document.querySelectorAll('[data-paso]').forEach(b=>{
    const i=Number(b.dataset.paso);b.disabled=i>maximo;
    b.classList.toggle('actual',i===numero);b.classList.toggle('hecho',i<numero);b.classList.toggle('habilitado',i<=maximo);
    b.querySelector('use').setAttribute('href','#i-'+(i<numero?'check':['subir','ajustes','play','tabla','bajar'][i-1]));
    if(i===numero)b.setAttribute('aria-current','step');else b.removeAttribute('aria-current');
  });
  $('linea-pasos').style.width=((numero-1)*25)+'%';
  $('vista').classList.toggle('ancha',numero===4);
  $('estado').textContent=borrador?'Sin correr':nombres[estado?.trabajo?.estado]||'Preparando';
  $('fecha-descarga').textContent=borrador?'':(estado?.trabajo?.creado||'').slice(0,16).replace('T',' ');
  if(numero===4)cargarTabla().catch(aviso);
  if(numero===0)cargarHistorial().catch(aviso);
  window.scrollTo({top:0,behavior:'instant'});
}
function nueva() {
  if(estado?.activo){borrador=false;ir(3);return;}
  borrador=true;tabla='descarga';desde=0;$('buscar').value='';
  for(const c of ['desde','hasta','concepto'])$(c).value='';
  ir(1);
}
function pintarListados() {
  const lista=estado.listados||[];
  if($('listados').dataset.firma!==JSON.stringify(lista)){
    $('listados').dataset.firma=JSON.stringify(lista);
    $('listados').replaceChildren(...lista.map((nombre,indice)=>{
      const fila=el('div','listado-facturas'), tile=el('span','tile descarga_facturas');tile.append(icono('planilla'));
      const quitar=el('button','btn fantasma chico','Quitar');quitar.type='button';quitar.disabled=estado.activo;
      quitar.setAttribute('aria-label','Quitar '+nombre);
      quitar.onclick=async()=>{try{await api('/api/quitar',{indice});await refrescar();}catch(e){aviso(e);}};
      fila.append(tile,el('strong','nombre',nombre),quitar);return fila;
    }));
  }
  $('cantidad-listados').textContent=lista.length?lista.length+' listado'+(lista.length===1?'':'s')+' elegido'+(lista.length===1?'':'s'):'Falta elegirlos';
  $('a-opciones').disabled=!lista.length||estado.activo;$('elegir-listados').disabled=estado.activo;
  $('ayuda-archivos').textContent=lista.length?'Todo listo para seguir.':'Falta elegir algún archivo.';
}
function pintarEjecucion() {
  const t=borrador?null:estado.trabajo;
  const nombre=t?.estado, activo=estado.activo;
  const esperando=estado.esperando;
  $('titulo-ejecucion').textContent=esperando?'Necesita una acción tuya':activo?'Descargando facturas':nombre==='terminada'?'Terminó bien':nombre==='cancelada'?'Descarga cancelada':nombre==='interrumpida'?'Descarga interrumpida':nombre==='error'?'No se pudo completar la descarga':'Lista para comenzar';
  $('mensaje-ejecucion').textContent=estado.preparando?'Preparando una copia de los listados…':estado.mensaje||(nombre==='terminada'?'Podés revisar los resultados y abrir los PDF guardados.':'Los resultados parciales quedan disponibles en el historial.');
  $('icono-ejecucion').className='icono-estado '+(esperando?'esperando':activo?'corriendo':nombre||'');
  $('icono-ejecucion').querySelector('use').setAttribute('href','#i-'+(esperando?'mano':activo?'refrescar':nombre==='terminada'?'check':'info'));
  $('avance').value=nombre==='terminada'?1:estado.avance||0;
  $('porcentaje').textContent=Math.round($('avance').value*100)+' %';
  mostrar('espera',esperando);$('continuar').disabled=!esperando;
  const error=estado.error||t?.error||'';mostrar('error-ejecucion',Boolean(error));$('error-texto').textContent=error;
  $('registro').textContent=(estado.registro||[]).join('\n');
  mostrar('cancelar',activo);$('cancelar').disabled=estado.preparando||nombre==='cancelando';
  $('a-resultados').disabled=activo||!t;
  mostrar('registro-descargar',Boolean(t)&&!estado.preparando);
  $('registro-descargar').href=enlace('registro');
  const resumen=t?.resumen;
  if(resumen){
    const texto=`${resumen.facturas_unicas||0} facturas únicas · ${resumen.repeticiones_omitidas||0} repeticiones omitidas · ${resumen.filas_a_revisar||0} filas a revisar`;
    $('resumen').replaceChildren(el('p',null,texto));
  }else $('resumen').replaceChildren(el('p',null,'Podés consultar los resultados que llegaron a guardarse.'));
  $('csv-descarga').href=enlace('descarga');$('csv-revisar').href=enlace('entrada_a_revisar');$('exportar-tabla').href=enlace(tabla);
}
async function refrescar() {
  const anterior=estado;estado=await api('/api/estado');proteccion=estado.proteccion;
  if(!inicializado){
    for(const campo of campos)$(campo).value=estado.opciones[campo]||'';
    aplicarTema(estado.opciones.tema);$('conexion').open=!estado.opciones.origen;
    inicializado=true;
  }
  $('version').textContent=' · Versión '+estado.version;
  $('actividad').classList.toggle('activo',estado.activo);
  $('iniciar').disabled=estado.activo;
  for(const campo of campos)$(campo).disabled=estado.activo;
  $('elegir-destino').disabled=estado.activo;$('importar').disabled=estado.activo;
  pintarListados();pintarEjecucion();
  $('estado').textContent=borrador?'Sin correr':nombres[estado.trabajo?.estado]||'Preparando';
  if(anterior?.activo&&!estado.activo){ir(paso||3);}
}
async function cargarHistorial() {
  const trabajos=await api('/api/historial');$('cantidad-historial').textContent=trabajos.length;
  const firma=JSON.stringify(trabajos);if(firma===ultimoHistorial)return;ultimoHistorial=firma;
  if(!trabajos.length){const vacio=el('div','vacio historial-vacio');vacio.append(icono('factura'),el('h2',null,'Todavía no hiciste ninguna descarga'),el('p',null,'Agregá tu listado y seguí los pasos. Las descargas quedarán guardadas acá.'));$('historial').replaceChildren(vacio);return;}
  const marco=el('div','tarjeta marco-grilla'),grilla=el('table','tabla-historial'),cabecera=el('thead'),tr=el('tr');
  for(const titulo of ['Fecha y hora','Estado','Listados',''])tr.append(el('th',null,titulo));cabecera.append(tr);grilla.append(cabecera);
  const cuerpo=el('tbody');
  for(const t of trabajos){
    const fila=el('tr'),chip=el('span','chip borde',nombres[t.estado]||t.estado),celda=el('td');celda.append(chip);
    const boton=el('button','btn fantasma chico','Ver resultados');boton.disabled=estado?.activo;
    boton.onclick=async()=>{try{await api('/api/seleccionar',{id:t.id});borrador=false;await refrescar();desde=0;$('buscar').value='';ir(4);}catch(e){aviso(e);}};
    const acciones=el('td');acciones.append(boton);
    fila.append(el('td',null,t.creado.slice(0,16).replace('T',' ')),celda,el('td',null,t.archivos.join(', ')),acciones);cuerpo.append(fila);
  }
  grilla.append(cuerpo);marco.append(grilla);$('historial').replaceChildren(marco);
}
async function cargarTabla() {
  const numero=++consulta;
  const p=new URLSearchParams({tabla,desde:String(desde),buscar:$('buscar').value});
  if(estado?.trabajo)p.set('id',estado.trabajo.id);
  const r=await api('/api/tabla?'+p);if(numero!==consulta)return;total=r.total;
  const th=el('tr');for(const nombre of r.columnas)th.append(el('th',null,nombre));$('encabezados').replaceChildren(th);
  const filas=r.filas.map(valores=>{const fila=el('tr');for(const valor of valores){const td=el('td',null,valor);td.title=valor;fila.append(td);}return fila;});
  if(!filas.length){const fila=el('tr'),celda=el('td','estado-vacio','No hay filas para esta búsqueda.');celda.colSpan=Math.max(1,r.columnas.length);fila.append(celda);filas.push(fila);}
  $('filas').replaceChildren(...filas);
  $('conteo').textContent=`${total?desde+1:0}–${Math.min(desde+250,total)} de ${total} filas`;
  $('anterior').disabled=desde===0;$('siguiente').disabled=desde+250>=total;
  $('exportar-tabla').href=enlace(tabla);
  document.querySelectorAll('[data-tabla]').forEach(b=>b.classList.toggle('activa',b.dataset.tabla===tabla));
}

accion('nueva',nueva);accion('otra',nueva);
for(const id of ['inicio-link','nav-facturas','volver'])accion(id,()=>ir(0));
accion('nav-historial',async()=>{ir(0);await cargarHistorial();$('titulo-historial').scrollIntoView({behavior:'smooth'});});
accion('refrescar-historial',()=>{ultimoHistorial='';return cargarHistorial();});
accion('a-opciones',()=>ir(2));accion('a-archivos',()=>ir(1));accion('a-resultados',()=>ir(4));accion('a-exportar',()=>ir(5));accion('volver-ejecucion',()=>ir(3));accion('volver-resultados',()=>ir(4));
document.querySelectorAll('[data-paso]').forEach(b=>b.onclick=()=>ir(Number(b.dataset.paso)));
for(const id of ['ayuda-abrir','ayuda-inicio','ayuda-paso'])accion(id,()=>{menu(false);$('ayuda').showModal();});
accion('acerca',()=>{menu(false);$('acerca-dialogo').showModal();});
accion('menu-boton',()=>menu($('menu').classList.contains('oculto')));
document.addEventListener('click',e=>{if(!e.target.closest('.menu-envoltura'))menu(false);});
document.addEventListener('keydown',e=>{if(e.key==='Escape')menu(false);});
accion('elegir-listados',async()=>{await api('/api/elegir',{tipo:'listados'});await refrescar();});
accion('elegir-destino',async()=>{const r=await api('/api/elegir',{tipo:'destino'});if(r.valor)$('destino').value=r.valor;});
accion('importar',async()=>{const r=await api('/api/elegir',{tipo:'configuracion'});if(r.opciones)for(const [k,v] of Object.entries(r.opciones))$(k).value=v;});
accion('continuar',async()=>{await api('/api/continuar',{});await refrescar();});
accion('cancelar',async()=>{await api('/api/cancelar',{});await refrescar();});
for(const id of ['abrir-destino','carpeta-menu'])accion(id,()=>{menu(false);return api('/api/abrir',{id:estado?.trabajo?.id});});
accion('tema',async()=>{const tema=document.documentElement.dataset.tema==='oscuro'?'claro':'oscuro';await api('/api/tema',{tema});aplicarTema(tema);});
accion('salir',()=>{menu(false);if(!$('dialogo').open)$('dialogo').showModal();});
$('dialogo').addEventListener('close',async()=>{if($('dialogo').returnValue==='salir'){try{await api('/api/salir',{});cerrando=true;}catch(e){aviso(e);}}});
$('opciones').addEventListener('submit',async e=>{
  e.preventDefault();$('iniciar').disabled=true;
  try{await api('/api/iniciar',Object.fromEntries(campos.map(c=>[c,$(c).value])));borrador=false;await refrescar();ir(3);}
  catch(error){aviso(error);$('iniciar').disabled=false;}
});
$('opciones').addEventListener('invalid',()=>{$('conexion').open=true;},true);
document.querySelectorAll('[data-tabla]').forEach(b=>b.onclick=()=>{tabla=b.dataset.tabla;desde=0;$('buscar').value='';cargarTabla().catch(aviso);});
$('buscar').addEventListener('input',()=>{clearTimeout(buscando);buscando=setTimeout(()=>{desde=0;cargarTabla().catch(aviso);},250);});
accion('anterior',()=>{desde=Math.max(0,desde-250);return cargarTabla();});accion('siguiente',()=>{desde+=250;return cargarTabla();});

(async()=>{
  try{const clave=new URLSearchParams(location.hash.slice(1)).get('acceso');history.replaceState(null,'',location.pathname);if(clave)await api('/sesion',{clave});await refrescar();ir(0);}
  catch(e){aviso(e);}
  async function sondear(){if(cerrando)return;try{await refrescar();}catch(e){aviso(e);}setTimeout(sondear,800);}
  setTimeout(sondear,800);
})();

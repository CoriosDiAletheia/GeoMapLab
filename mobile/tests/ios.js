/* Prueba en el simulador de iOS: la corre la app de depuración cuando se abre con GML_PRUEBA. Hace mapas y un reporte de verdad en un lugar público. */
const pausa = ms => new Promise(r => setTimeout(r, ms)), pasos = [], t0 = performance.now();
const anota = (que, v) => { pasos.push([que, Math.round((performance.now() - t0) / 1000), v]); Nativo.llamar('nota', JSON.stringify(pasos)); };
const acaba = async () => { while (!Motor.trabajo || Motor.trabajo.estado === 'activo') await pausa(200); const t = Motor.trabajo; return { estado: t.estado, error: t.error, segundos: t.segundos, fallos: t.resultado?.fallos, hechos: t.resultado?.hechos?.map(h => [h.clave, h.px]), pdf: t.resultado?.pdf }; };
while (typeof motorListo === 'undefined' || !motorListo) await pausa(200);
anota('motor', { plataforma: Nativo.plataforma, memoria: EST.movil.memoria_mb, tope: EST.tope_px, infra: !!EST.infra?.lista });
if (!(await api('areas')).length) await api('areas', { tipo: 'circulo', centro: [19.5126, -103.6174], radio_m: 1500, nombre: 'Volcán de Colima' });
await cargarAreas(); elegirArea(E.areas[0].id); await pausa(2000); anota('area', E.areas.length);
G.sel = new Set(MAPAS); G.o.res_todas = null; mostrarIzq('generar'); await pausa(1000);
$('#g-ir').click(); await pausa(1500); const m = await acaba(); anota('mapas', m);
await pausa(2500);
void arrancar('reporte', { area: E.areas[0].id, opciones: { distancias_m: [1000], filtros: {}, mapas: true, relieve: '' } });
await pausa(1500); const r = await acaba(); anota('reporte', r);
const archivos = (await (await Nativo.traer('lista', { raiz: 'resultados' })).json()).filter(x => x[1] >= 0).map(x => x.slice(0, 2)); anota('archivos', archivos);
const k = await api('claves/guardar', { proveedor: 'opentopography', valor: 'notarealkey0123456789abcdef012345' }), b = await api('claves/borrar', { proveedor: 'opentopography' }); anota('clave', [k[0].puesta, b[0].puesta]);
const bien = m.estado === 'listo' && !m.fallos?.length && m.hechos?.length === MAPAS.length && r.estado === 'listo' && !!r.pdf && archivos.some(x => x[0].endsWith('.pdf') && x[1] > 20000);
anota('fin', bien);
return bien;

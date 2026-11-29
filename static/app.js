/* Compatibilidad Espacial · frontend
   Consume la API de app.py y dibuja los resultados con Plotly. */
(() => {
  'use strict';

  const CFG = JSON.parse(document.getElementById('config').textContent);

  const NIVEL_COLOR = { 'ALTO': '#1B8A4B', 'MODERADO': '#B88A00', 'BAJO': '#CC6414', 'MUY BAJO': '#C23049' };
  const INK = '#111B26';
  const REF_COLORS = ['#2E7D6B', '#B07A00', '#7A5AA6'];
  const GRID = '#D5DADE';
  const FONT = { family: 'Instrument Sans, Helvetica, Arial, sans-serif', color: INK };
  const PLOT_CFG = { displayModeBar: false, responsive: true };

  const VARS_SERIE = {
    'Temperatura media (°C)': ['T2M', 'temp'],
    'Amplitud térmica diaria (°C)': ['T2M_RANGE', 'rango_t'],
    'Precipitación (mm/día)': ['PRECTOTCORR', null],
  };

  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  const state = {
    destino: 'Luna',
    lugares: [],
    sitio: null,
    ev: null,
    scan: null,
    series: new Map(),
    serieVar: Object.keys(VARS_SERIE)[0],
    tokens: { buscar: 0, evaluar: 0, serie: 0, scan: 0 },
    cmrKey: null,
    poll: null,
    baseCargada: false,
  };

  /* ------------------------------------------------------------ utilidades */

  async function api(url, opts) {
    const r = await fetch(url, opts);
    let data = null;
    try { data = await r.json(); } catch (_) { /* sin cuerpo */ }
    if (!r.ok) throw new Error((data && data.error) || `Error ${r.status}`);
    return data;
  }
  const post = (url, body) => api(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });

  const accent = () => getComputedStyle(document.body).getPropertyValue('--accent').trim() || '#2D5E87';
  function hexA(hex, a) {
    const h = hex.replace('#', '');
    const n = parseInt(h.length === 3 ? h.split('').map((c) => c + c).join('') : h, 16);
    return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`;
  }

  function plot(id, data, layout) {
    const el = document.getElementById(id);
    if (!el || typeof Plotly === 'undefined') return;
    if (!el.classList.contains('js-plotly-plot')) el.innerHTML = '';
    Plotly.react(el, data, Object.assign({ paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)', font: FONT }, layout), PLOT_CFG);
  }
  function resizePlots() {
    if (typeof Plotly === 'undefined') return;
    $$('.tabpanel:not([hidden]) .js-plotly-plot').forEach((p) => Plotly.Plots.resize(p));
  }

  function descargar(nombre, texto, mime) {
    const blob = new Blob([texto], { type: `${mime};charset=utf-8` });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = nombre;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  }
  const aCSV = (filas) => '\ufeff' + filas.map((f) => f.map((c) => `"${String(c ?? '').replace(/"/g, '""')}"`).join(',')).join('\r\n');
  const nombreSeguro = (t) => t.normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^\w-]+/g, '_').replace(/^_+|_+$/g, '') || 'lugar';

  function tablaHTML(cabeceras, filas) {
    return `<thead><tr>${cabeceras.map((h) => `<th>${esc(h)}</th>`).join('')}</tr></thead>` +
      `<tbody>${filas.map((f) => `<tr>${f.map((c) => `<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody>`;
  }

  const refsSeleccionadas = () => $$('input[name="ref"]:checked').map((i) => i.value);

  /* ------------------------------------------------------------ pestañas */

  function mostrarTab(id) {
    $$('.tab').forEach((t) => {
      const on = t.dataset.tab === id;
      t.setAttribute('aria-selected', on);
      t.tabIndex = on ? 0 : -1;
    });
    $$('.tabpanel').forEach((p) => { p.hidden = p.id !== `tab-${id}`; });
    requestAnimationFrame(resizePlots);
    if (id === 'base') cargarBase();
  }
  $$('.tab').forEach((t) => {
    t.addEventListener('click', () => mostrarTab(t.dataset.tab));
    t.addEventListener('keydown', (e) => {
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      const tabs = $$('.tab');
      const i = tabs.indexOf(t);
      const sig = tabs[(i + (e.key === 'ArrowRight' ? 1 : tabs.length - 1)) % tabs.length];
      sig.focus();
      mostrarTab(sig.dataset.tab);
    });
  });
  window.addEventListener('resize', () => requestAnimationFrame(resizePlots));

  /* ------------------------------------------------------------ búsqueda */

  const selRes = $('#resultados');
  const btnAnalizar = $('#btnAnalizar');

  function actualizarBoton() {
    btnAnalizar.disabled = !state.lugares.length;
  }

  async function buscar() {
    const q = $('#consulta').value.trim();
    const token = ++state.tokens.buscar;
    const msg = $('#busqueda-msg');
    if (!q) {
      state.lugares = [];
      selRes.innerHTML = '';
      selRes.disabled = true;
      msg.textContent = 'Escribe el nombre de un lugar.';
      actualizarBoton();
      return;
    }
    msg.textContent = 'Buscando…';
    let lugares = [];
    try { lugares = await api(`/api/buscar?q=${encodeURIComponent(q)}`); } catch (_) { lugares = null; }
    if (token !== state.tokens.buscar) return;
    if (lugares === null) {
      msg.textContent = 'No se pudo consultar el buscador. Revisa tu conexión.';
      lugares = [];
    } else {
      msg.textContent = lugares.length ? '' : 'No se encontró ese lugar.';
    }
    state.lugares = lugares;
    selRes.innerHTML = lugares.map((l, i) => `<option value="${i}">${esc(l.etiqueta)}</option>`).join('');
    selRes.disabled = !lugares.length;
    actualizarBoton();
  }
  let tBusca;
  $('#consulta').addEventListener('input', () => { clearTimeout(tBusca); tBusca = setTimeout(buscar, 450); });
  $('#consulta').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !btnAnalizar.disabled) { clearTimeout(tBusca); btnAnalizar.click(); } });

  /* ------------------------------------------------------------ destino */

  function cambiarDestino(nombre) {
    if (nombre === state.destino) return;
    state.destino = nombre;
    document.body.dataset.destino = nombre;
    $$('.dest').forEach((b) => b.setAttribute('aria-pressed', b.dataset.dest === nombre));
    if (state.sitio) evaluar();
    if (state.scan || state.scanListo) cargarEscaneo();
  }
  $$('.dest').forEach((b) => b.addEventListener('click', () => cambiarDestino(b.dataset.dest)));

  /* ------------------------------------------------------------ análisis */

  function setMsg(html, error = false) {
    const m = $('#res-msg');
    m.hidden = !html;
    m.className = error ? 'msg notice error' : 'msg';
    if (html) m.innerHTML = html;
  }

  btnAnalizar.addEventListener('click', async () => {
    const lugar = state.lugares[Number(selRes.value) || 0];
    if (!lugar) return;
    mostrarTab('res');
    btnAnalizar.disabled = true;
    $('#res').hidden = true;
    $('#glosario').hidden = true;
    setMsg('<div class="spinner" aria-hidden="true"></div><h2>Consultando fuentes…</h2>' +
      '<p>NASA POWER, Open-Meteo, OpenTopoData y OpenStreetMap. Puede tardar unos segundos.</p>');
    try {
      state.sitio = await post('/api/sitio', { lugar, geologia: $('#geologia').value });
      await evaluar();
    } catch (e) {
      state.sitio = null;
      setMsg(`<h2>No se pudo completar el análisis</h2><p>${esc(e.message)}. Revisa tu conexión e inténtalo de nuevo.</p>`, true);
    } finally {
      actualizarBoton();
    }
  });

  async function evaluar() {
    if (!state.sitio) return;
    const token = ++state.tokens.evaluar;
    let ev;
    try {
      ev = await post('/api/evaluar', { sitio: state.sitio, destino: state.destino });
    } catch (e) {
      if (token === state.tokens.evaluar) setMsg(`<h2>No se pudo evaluar</h2><p>${esc(e.message)}</p>`, true);
      return;
    }
    if (token !== state.tokens.evaluar || ev.destino !== state.destino) return;
    state.ev = ev;
    renderResultado();
  }

  /* ------------------------------------------------------------ render del resultado */

  function renderResultado() {
    const ev = state.ev;
    setMsg(null);
    $('#res').hidden = false;
    $('#glosario').hidden = false;

    const aviso = $('#aviso');
    aviso.hidden = !ev.aviso;
    aviso.textContent = ev.aviso || '';

    renderMarcador(ev);
    dibujarRadar();
    renderVeredicto(ev);
    dibujarRanking(ev);
    renderPerfiles(ev);
    renderTabla(ev);
    $('#informe').textContent = ev.informe;
    dibujarMapa(ev);
    cargarSerie();
    cargarCmr();
    requestAnimationFrame(resizePlots);
  }

  function renderMarcador(ev) {
    const color = NIVEL_COLOR[ev.nivel.clave];
    $('#sc-titulo').innerHTML = `${esc(ev.sitio.nombre)} <span>frente a</span> ${esc(ev.destino)}`;
    $('#sc-val').textContent = ev.indice;
    const nv = $('#sc-nivel');
    nv.textContent = ev.nivel.etiqueta;
    nv.style.color = color;
    const conDato = ev.cats.filter((c) => ev.puntajes[c] !== null).length;
    $('#sc-sub').textContent = `Calculado con ${conDato} de ${ev.cats.length} variables.`;

    const clamp = (v) => Math.max(0, Math.min(100, v));
    const on = { 'MUY BAJO': 0, 'BAJO': 1, 'MODERADO': 2, 'ALTO': 3 }[ev.nivel.clave];
    const segs = [['muy', 20], ['bajo', 20], ['mod', 20], ['alto', 40]]
      .map(([c, f], i) => `<i class="seg ${c}${i === on ? ' on' : ''}" style="flex:${f}"></i>`).join('');
    const refs = Object.entries(ev.refs)
      .map(([n, r]) => `<span class="mark-ref" style="left:${clamp(r.global_)}%" title="${esc(n)}: ${r.global_.toFixed(0)}%"></span>`).join('');
    $('#scale-track').innerHTML = `${segs}${refs}<span class="mark-site" style="left:${clamp(ev.global_)}%"><b>${esc(ev.indice)}</b></span>`;
  }

  function dibujarRadar() {
    const ev = state.ev;
    if (!ev) return;
    const acc = accent();
    const cats = ev.cats;
    const th = [...cats, cats[0]];
    const cerrar = (v) => [...v, v[0]];
    const traces = [
      { type: 'scatterpolar', r: cerrar(cats.map(() => 100)), theta: th, fill: 'toself', name: `Objetivo: ${ev.destino}`,
        line: { color: acc, width: 2 }, fillcolor: hexA(acc, 0.12) },
      { type: 'scatterpolar', r: cerrar(cats.map((c) => ev.puntajes[c] ?? 0)), theta: th, fill: 'toself', name: ev.sitio.nombre,
        line: { color: INK, width: 3 }, fillcolor: hexA(INK, 0.16) },
    ];
    refsSeleccionadas().forEach((n, i) => {
      const r = ev.refs[n];
      if (!r) return;
      traces.push({ type: 'scatterpolar', r: cerrar(cats.map((c) => r.puntajes[c] ?? 0)), theta: th, name: n,
        line: { color: REF_COLORS[i % 3], dash: 'dot', width: 2 } });
    });
    plot('radar', traces, {
      polar: { radialaxis: { visible: true, range: [0, 100], gridcolor: GRID, linecolor: GRID }, angularaxis: { gridcolor: GRID }, bgcolor: 'rgba(255,255,255,.6)' },
      legend: { orientation: 'h', y: -0.08 },
      margin: { l: 60, r: 60, t: 20, b: 40 },
    });
  }

  function renderVeredicto(ev) {
    const v = ev.veredicto;
    const lista = (arr) => arr.map(([c, x]) => `${esc(c)} (${x.toFixed(0)})`).join(', ');
    let h = `<p class="lead"><strong>${esc(v.sitio)}</strong> frente a <strong>${esc(v.destino)}</strong>.</p>`;
    if (v.fuertes.length) h += `<p><strong>Coincide en:</strong> ${lista(v.fuertes)}</p>`;
    if (v.debiles.length) h += `<p><strong>No coincide en:</strong> ${lista(v.debiles)}</p>`;
    h += v.supera.length
      ? `<p><strong>Supera a:</strong> ${v.supera.map(esc).join(', ')}</p>`
      : '<p>No supera a ninguno de los análogos de la base de referencia.</p>';
    if (v.mejor) h += `<p>Mejor análogo de referencia: <strong>${esc(v.mejor.nombre)}</strong> (${v.mejor.valor.toFixed(0)}%).</p>`;
    h += '<hr><p class="small"><strong>Límites inevitables:</strong> la gravedad terrestre y la presión atmosférica no pueden replicarse en sitios reales, por eso no entran en el índice.</p>';
    if (v.sin_dato.length) h += `<p class="small">Sin datos para: ${v.sin_dato.map(esc).join(', ')}.</p>`;
    if (v.fallos.length) h += `<p class="small">Fuentes que no respondieron: ${v.fallos.map(esc).join(', ')}.</p>`;
    const box = $('#veredicto');
    box.style.setProperty('--nivel', NIVEL_COLOR[ev.nivel.clave]);
    box.innerHTML = h;
  }

  function dibujarRanking(ev) {
    const r = [...ev.ranking].reverse();
    plot('ranking', [{
      type: 'bar', orientation: 'h', x: r.map((x) => x.valor), y: r.map((x) => x.nombre),
      marker: { color: r.map((x) => (x.propio ? INK : '#9AA5AF')) },
      text: r.map((x) => `${x.valor.toFixed(0)}%`), textposition: 'outside', cliponaxis: false,
    }], {
      xaxis: { range: [0, 112], gridcolor: GRID, zeroline: false },
      yaxis: { automargin: true },
      height: Math.max(220, 52 * r.length + 40), margin: { l: 20, r: 30, t: 10, b: 30 },
    });
  }

  function renderPerfiles(ev) {
    const p = ev.perfiles;
    $('#perfiles-nota').textContent =
      'Compara el patrón de puntajes por variable (no solo el nivel del índice) con los análogos de la base de referencia' +
      (p.con_escaneo ? ' y con los análogos conocidos de tu escaneo.' : '. Usa «Escanear candidatos» para sumar más análogos a esta comparación.');
    const cont = $('#perfiles');
    if (!p.items.length) { cont.innerHTML = '<p class="muted">No hay datos suficientes para comparar perfiles.</p>'; return; }
    cont.innerHTML = p.items.map((x) => {
      const c = x.valor >= 80 ? NIVEL_COLOR.ALTO : x.valor >= 60 ? NIVEL_COLOR.MODERADO : NIVEL_COLOR.BAJO;
      return `<div class="profile" style="--c:${c}"><h4>${esc(x.nombre)}</h4><div class="pct">${x.valor.toFixed(0)}%</div><p>Parecido de perfil</p></div>`;
    }).join('');
  }

  function renderTabla(ev) {
    $('#tabla').innerHTML = tablaHTML(ev.tabla.columnas, ev.tabla.filas);
  }

  function dibujarMapa(ev) {
    const refs = Object.entries(ev.refs);
    plot('mapa', [
      { type: 'scattergeo', mode: 'markers', name: 'Buscado', lat: [ev.sitio.lat], lon: [ev.sitio.lon], text: [ev.sitio.nombre],
        hoverinfo: 'text', marker: { size: 13, color: INK, line: { width: 2, color: '#fff' } } },
      { type: 'scattergeo', mode: 'markers', name: 'Análogo de referencia', lat: refs.map(([, r]) => r.lat), lon: refs.map(([, r]) => r.lon),
        text: refs.map(([n]) => n), hoverinfo: 'text', marker: { size: 10, color: accent(), line: { width: 1, color: '#fff' } } },
    ], mapaLayout());
  }

  function mapaLayout() {
    return {
      geo: { projection: { type: 'natural earth' }, showcoastlines: true, coastlinecolor: '#8A96A1', showland: true, landcolor: '#DCE1E3',
        showocean: true, oceancolor: '#F5F8F9', showcountries: true, countrycolor: '#BFC7CC', showframe: false, bgcolor: 'rgba(0,0,0,0)' },
      margin: { l: 0, r: 0, t: 0, b: 0 }, height: 400, legend: { orientation: 'h', y: 0 },
    };
  }

  /* ------------------------------------------------------------ serie histórica */

  function serie(lat, lon) {
    const k = `${lat},${lon}`;
    if (!state.series.has(k)) {
      state.series.set(k, api(`/api/serie?lat=${lat}&lon=${lon}`).catch(() => null).then((r) => {
        if (!r) state.series.delete(k);
        return r;
      }));
    }
    return state.series.get(k);
  }

  function pendiente(xs, ys) {
    const n = xs.length;
    const mx = xs.reduce((a, b) => a + b, 0) / n;
    const my = ys.reduce((a, b) => a + b, 0) / n;
    let num = 0, den = 0;
    xs.forEach((x, i) => { num += (x - mx) * (ys[i] - my); den += (x - mx) ** 2; });
    return den ? num / den : 0;
  }

  function initControlesSerie() {
    const cont = $('#serie-vars');
    cont.innerHTML = Object.keys(VARS_SERIE)
      .map((v) => `<button type="button" role="radio" aria-checked="${v === state.serieVar}" data-v="${esc(v)}">${esc(v)}</button>`).join('');
    cont.addEventListener('click', (e) => {
      const b = e.target.closest('button');
      if (!b) return;
      state.serieVar = b.dataset.v;
      $$('button', cont).forEach((x) => x.setAttribute('aria-checked', x === b));
      cargarSerie();
    });
    $('#serie-anom').addEventListener('change', cargarSerie);
  }

  async function cargarSerie() {
    const ev = state.ev;
    if (!ev) return;
    const token = ++state.tokens.serie;
    $('#serie-titulo').textContent = `Últimos 20 años (${CFG.anioIni}–${CFG.anioFin}): ${ev.sitio.nombre} frente a los análogos`;
    const puntos = [{ nombre: ev.sitio.nombre, lat: ev.sitio.lat, lon: ev.sitio.lon }]
      .concat(refsSeleccionadas().map((n) => ({ nombre: n, lat: CFG.refs[n].lat, lon: CFG.refs[n].lon })));

    $('#serie-nota').textContent = 'Consultando NASA POWER…';
    const datos = await Promise.all(puntos.map((p) => serie(p.lat, p.lon)));
    if (token !== state.tokens.serie) return;

    const [colApi, claveDest] = VARS_SERIE[state.serieVar];
    const anomalia = $('#serie-anom').checked;
    const utiles = [];
    puntos.forEach((p, i) => {
      const d = datos[i];
      if (!d) return;
      const xs = [], ys = [];
      d.anios.forEach((a, j) => { if (d[colApi][j] !== null && d[colApi][j] !== undefined) { xs.push(a); ys.push(d[colApi][j]); } });
      if (xs.length >= 5) utiles.push({ nombre: p.nombre, xs, ys, i });
    });

    if (!utiles.length) {
      if (typeof Plotly !== 'undefined') Plotly.purge('serie');
      $('#serie').innerHTML = '<p class="muted">NASA POWER no devolvió la serie histórica para estos puntos. Intenta de nuevo en un momento.</p>';
      $('#tendencias').innerHTML = '';
      $('#serie-nota').textContent = '';
      return;
    }

    const colores = [INK, ...REF_COLORS];
    const trazas = utiles.map((u, k) => {
      const media = u.ys.reduce((a, b) => a + b, 0) / u.ys.length;
      return { type: 'scatter', mode: 'lines+markers', name: u.nombre, x: u.xs, y: anomalia ? u.ys.map((y) => y - media) : u.ys,
        line: { color: colores[u.i % colores.length], width: k === 0 ? 3 : 2, dash: k === 0 ? 'solid' : 'dot' } };
    });
    const unidad = state.serieVar.split('(')[1].replace(')', '');
    plot('serie', trazas, {
      xaxis: { title: 'Año', dtick: 2, gridcolor: GRID },
      yaxis: { title: state.serieVar + (anomalia ? ' (diferencia)' : ''), gridcolor: GRID, zeroline: anomalia },
      legend: { orientation: 'h', y: 1.14 }, height: 380, margin: { l: 60, r: 20, t: 30, b: 50 },
    });

    $('#tendencias').innerHTML = utiles.map((u) => {
      const p = pendiente(u.xs, u.ys) * 10;
      return `<div class="stat"><span>Tendencia: ${esc(u.nombre)}</span><b>${p >= 0 ? '+' : ''}${p.toFixed(2)} ${esc(unidad)}/década</b></div>`;
    }).join('');

    let nota = 'Fuente: NASA POWER (promedio anual de datos mensuales, comunidad RE). Los años sin al menos 6 meses de datos se omiten.';
    const dest = CFG.destinos[ev.destino];
    if (claveDest && dest && claveDest in dest) {
      nota = `Referencia: ${ev.destino} ≈ ${dest[claveDest]} ${unidad.split('/')[0]} (valor típico, sin variación apreciable en 20 años; no se grafica para no aplastar la escala). ` + nota;
    }
    $('#serie-nota').textContent = nota;
  }

  /* ------------------------------------------------------------ catálogo CMR */

  async function cargarCmr() {
    const s = state.ev.sitio;
    const key = `${s.lat},${s.lon}`;
    if (state.cmrKey === key) return;
    state.cmrKey = key;
    $('#cmr-intro').innerHTML = `Misiones de observación de la Tierra de la NASA que cubren las coordenadas de <strong>${esc(s.nombre)}</strong>:`;
    $('#cmr').innerHTML = '<li class="muted">Consultando catálogo CMR de la NASA…</li>';
    $('#cmr-nota').textContent = '';
    let items = [];
    try { items = await api(`/api/cmr?lat=${s.lat}&lon=${s.lon}`); } catch (_) { items = []; }
    if (state.cmrKey !== key) return;
    if (items.length) {
      $('#cmr').innerHTML = items.map((t) => `<li>${esc(t)}</li>`).join('');
      $('#cmr-nota').textContent = 'Metadatos obtenidos vía API CMR de la NASA. Los datos crudos pueden descargarse desde search.earthdata.nasa.gov.';
    } else {
      $('#cmr').innerHTML = '<li class="muted">No se encontraron datasets directos para este punto (o la API no respondió).</li>';
    }
  }

  /* ------------------------------------------------------------ descargas */

  $('#dl-informe').addEventListener('click', () => {
    if (state.ev) descargar(`informe_${state.ev.archivo}.txt`, state.ev.informe, 'text/plain');
  });
  $('#dl-csv').addEventListener('click', () => {
    if (state.ev) descargar(`datos_${state.ev.archivo}.csv`, aCSV([state.ev.tabla.columnas, ...state.ev.tabla.filas]), 'text/csv');
  });

  /* ------------------------------------------------------------ superposiciones */

  $$('input[name="ref"]').forEach((c) => c.addEventListener('change', () => {
    if (!state.ev) return;
    dibujarRadar();
    cargarSerie();
  }));

  /* ------------------------------------------------------------ escaneo */

  $('#btnScan').addEventListener('click', async () => {
    mostrarTab('scan');
    $('#scan-msg').hidden = true;
    $('#scan').hidden = true;
    $('#scan-progreso').hidden = false;
    $('#scan-progreso-txt').textContent = 'Iniciando escaneo…';
    $('#scan-barra').style.width = '0%';
    try {
      const e = await post('/api/escaneo/iniciar');
      progresoEscaneo(e);
      iniciarPolling();
    } catch (err) {
      $('#scan-progreso').hidden = true;
      $('#scan-msg').hidden = false;
      $('#scan-msg').innerHTML = `<h2>No se pudo iniciar el escaneo</h2><p>${esc(err.message)}</p>`;
    }
  });

  function iniciarPolling() {
    clearInterval(state.poll);
    state.poll = setInterval(async () => {
      let e;
      try { e = await api('/api/escaneo/estado'); } catch (_) { return; }
      progresoEscaneo(e);
      if (e.estado === 'listo') {
        clearInterval(state.poll);
        await cargarEscaneo();
        if (state.sitio) evaluar(); // suma los análogos del escaneo a «Perfiles más parecidos»
      }
    }, 1000);
  }

  function progresoEscaneo(e) {
    if (e.estado !== 'corriendo') return;
    $('#scan-progreso').hidden = false;
    $('#scan').hidden = true;
    $('#scan-msg').hidden = true;
    $('#scan-progreso-txt').textContent = `Escaneando ${Math.min(e.hecho + 1, e.total)} de ${e.total}: ${e.actual}`;
    $('#scan-barra').style.width = `${(e.hecho / e.total) * 100}%`;
  }

  async function cargarEscaneo() {
    const token = ++state.tokens.scan;
    let r;
    try { r = await api(`/api/escaneo/resultado?destino=${encodeURIComponent(state.destino)}`); } catch (_) { return; }
    if (token !== state.tokens.scan || r.destino !== state.destino) return;
    if (!r.listo) return;
    state.scan = r;
    state.scanListo = true;
    renderEscaneo(r);
  }

  function renderEscaneo(r) {
    $('#scan-msg').hidden = true;
    $('#scan-progreso').hidden = true;
    $('#scan').hidden = false;
    const d = r.destino;
    const pc = (v) => (v === null || v === undefined ? '—' : `${v.toFixed(0)}%`);

    $('#scan-intro').innerHTML = `Evaluación de ${r.n} lugares contra <strong>${esc(d)}</strong>. Un lugar cuenta como análogo solo para el destino con el que se lo asocia (por ejemplo, Río Tinto se conoce como análogo de Marte, no de la Luna).`;
    $('#scan-metricas').innerHTML = [
      [`Promedio de análogos de ${d}`, pc(r.prom_analogos)],
      ['Análogos con nivel ALTO', `${r.altos_analogos} de ${r.n_analogos}`],
      ['Promedio de lugares de control', pc(r.prom_controles)],
      ['Controles bajo 40%', `${r.bajos_controles} de ${r.n_controles}`],
    ].map(([l, v]) => `<div class="metric"><span>${esc(l)}</span><b>${esc(v)}</b></div>`).join('');

    const cab = ['#', 'Lugar', 'Tipo', 'Terreno', 'Índice (%)', 'Nivel', 'Datos', 'Elev. (m)', 'Precip. (mm/día)'];
    $('#scan-tabla').innerHTML = `<thead><tr>${cab.map((h) => `<th>${esc(h)}</th>`).join('')}</tr></thead><tbody>` +
      r.filas.map((f) => {
        const c = NIVEL_COLOR[f.nivel];
        return `<tr><td>${f.pos}</td><td>${esc(f.nombre)}</td><td>${esc(f.tipo)}</td><td>${esc(f.terreno)}</td>` +
          `<td><div class="idx"><div class="bar"><i style="width:${f.indice}%;background:${c}"></i></div><b>${f.indice}</b></div></td>` +
          `<td class="nv" style="color:${c}">${esc(f.nivel.charAt(0) + f.nivel.slice(1).toLowerCase())}</td>` +
          `<td>${esc(f.datos)}</td><td>${esc(f.elev)}</td><td>${esc(f.precip)}</td></tr>`;
      }).join('') + '</tbody>';
    $('#scan-nota').textContent = 'Los pesos y umbrales del modelo se ajustaron mirando análogos conocidos, así que este escaneo no es una validación independiente. ' +
      `La columna «Datos» indica cuántas de las ${CFG.nCats} variables del índice tuvieron información; con menos, el índice es menos fiable. Las coordenadas son aproximadas.`;

    const inv = [...r.filas].reverse();
    plot('scan-bar', [{
      type: 'bar', orientation: 'h', x: inv.map((f) => f.g), y: inv.map((f) => f.nombre),
      marker: { color: inv.map((f) => NIVEL_COLOR[f.nivel]) },
      text: inv.map((f) => `${f.g.toFixed(0)}%`), textposition: 'outside', cliponaxis: false,
    }], {
      xaxis: { range: [0, 112], gridcolor: GRID, zeroline: false }, yaxis: { automargin: true },
      height: Math.max(300, 32 * r.filas.length + 60), margin: { l: 20, r: 30, t: 10, b: 30 },
    });

    const niveles = ['ALTO', 'MODERADO', 'BAJO', 'MUY BAJO'];
    plot('scan-mapa', niveles.map((n) => {
      const fs = r.filas.filter((f) => f.nivel === n);
      return { type: 'scattergeo', mode: 'markers', name: n, lat: fs.map((f) => f.lat), lon: fs.map((f) => f.lon),
        text: fs.map((f) => `${f.nombre}: ${f.indice}%`), hoverinfo: 'text',
        marker: { size: 11, color: NIVEL_COLOR[n], line: { width: 1, color: '#fff' } } };
    }).filter((t) => t.lat.length), Object.assign(mapaLayout(), { height: 420 }));

    requestAnimationFrame(resizePlots);
  }

  $('#dl-scan').addEventListener('click', () => {
    const r = state.scan;
    if (!r) return;
    const cab = ['#', 'Lugar', 'Tipo', 'Terreno', 'Índice (%)', 'Nivel', 'Datos', 'Elev. (m)', 'Precip. (mm/día)'];
    const filas = r.filas.map((f) => [f.pos, f.nombre, f.tipo, f.terreno, f.indice, f.nivel, f.datos, f.elev, f.precip]);
    descargar(`escaneo_${r.destino}.csv`, aCSV([cab, ...filas]), 'text/csv');
  });

  /* ------------------------------------------------------------ base de referencia */

  async function cargarBase() {
    if (state.baseCargada) return;
    const cont = $('#base-contenido');
    let b;
    try { b = await api('/api/base'); } catch (e) {
      cont.innerHTML = `<p class="muted">No se pudo cargar la base de referencia (${esc(e.message)}).</p>`;
      return;
    }
    state.baseCargada = true;
    const tabla = (cab, filas) => `<div class="table-wrap"><table class="data">${tablaHTML(cab, filas)}</table></div>`;
    cont.innerHTML =
      '<h3 class="sec-title">Destinos</h3>' +
      tabla(['Destino', 'Lat.', 'Lon.', 'Temp. (°C)', 'Amplitud (°C)', 'Presión (kPa)', 'Dosis (mSv/día)', 'Gravedad (m/s²)'],
        b.destinos.map((d) => [d.nombre, d.lat, d.lon, d.temp, d.rango_t, d.presion, d.dosis, d.gravedad])) +
      '<h3 class="sec-title">Análogos de referencia</h3>' +
      tabla(['Nombre', 'Lat.', 'Lon.', 'Temp. (°C)', 'Amplitud (°C)', 'Elev. (m)', 'Presión (kPa)', 'Dosis (mSv/día)', 'Precip. (mm/día)', 'Terreno', 'Nota'],
        b.refs.map((r) => [r.nombre, r.lat, r.lon, r.temp, r.rango_t, r.elev, r.presion, r.dosis, r.precip, r.geologia, r.nota])) +
      '<h3 class="sec-title">Candidatos del escaneo</h3>' +
      tabla(['Lugar', 'Latitud', 'Longitud', 'Terreno', 'Tipo', 'Análogo de'],
        b.candidatos.map((c) => [c.nombre, c.lat, c.lon, c.geologia, c.tipo, c.analogo_de]));
  }

  /* ------------------------------------------------------------ inicio */

  initControlesSerie();
  buscar();
  api('/api/escaneo/estado').then((e) => {
    if (e.estado === 'listo') cargarEscaneo();
    else if (e.estado === 'corriendo') { progresoEscaneo(e); iniciarPolling(); }
  }).catch(() => {});
})();

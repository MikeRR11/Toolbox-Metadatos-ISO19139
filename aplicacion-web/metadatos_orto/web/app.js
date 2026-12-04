"use strict";
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const form = $("#formulario");
let OPC = {};
let ultimoAnalisis = null;
const producto = () => $('input[name="producto"]:checked').value;
const API_PRODUCTO = { orto: "/api", mdt: "/api/mdt", gdb: "/api/gdb" };
const TEXTOS_PRODUCTO = {
  orto: { raster: "Ortoimagen (GeoTIFF)", fecha: "Fecha del vuelo", nombre: "Orto{GSD}_{DIVIPOLA}_{AAAAMMDD}", escala: "según el GSD",
          titulo: "Ortoimagen. Departamento de … GSD … cm. Año …", resumen: "Se redacta con ubicación, área, GSD, escala, sensor y fecha del vuelo." },
  mdt: { raster: "Modelo digital de terreno (GeoTIFF)", fecha: "Fecha del vuelo", nombre: "MDT{malla}_{DIVIPOLA}_{AAAAMMDD}", escala: "según la malla",
         titulo: "Modelo Digital de Terreno. Departamento de … Malla … m. Año …", resumen: "Se redacta con ubicación, área, malla, escala, insumo y fecha del vuelo." },
  gdb: { raster: "", fecha: "Fecha de las imágenes fuente", nombre: "Carto{escala}_{DIVIPOLA}_{AAAAMMDD}", escala: "la del nombre Carto{escala}_…",
         titulo: "Cartografía básica vectorial. Departamento de … Escala 1:… Año …", resumen: "Se redacta con ubicación, área, escala, modo de captura, sensor y fechas." },
};

// ------------------------------------------------------------------ utilidades
async function api(ruta, cuerpo, metodo) {
  const r = await fetch(ruta, cuerpo === undefined ? {} : {
    method: metodo || "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cuerpo),
  });
  const datos = await r.json().catch(() => ({}));
  if (!r.ok) throw Object.assign(new Error(datos.detalle || `Error ${r.status}`), { estado: r.status, datos });
  return datos;
}
const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const num = (v, d = 2) => Number(v).toLocaleString("es-CO", { minimumFractionDigits: d, maximumFractionDigits: d });
const opcion = (valor, texto) => `<option value="${esc(valor)}">${esc(texto)}</option>`;
const llenar = (sel, mapa) => { sel.innerHTML = Object.entries(mapa).map(([v, t]) => opcion(v, t)).join(""); };
function estado(el, texto, clase = "tenue") { el.textContent = texto; el.className = clase; }
function ocupado(boton, si) { boton.disabled = si; }

// ------------------------------------------------------------------ formulario <-> objeto
function poner(obj, ruta, valor) {
  const partes = ruta.split(".");
  let o = obj;
  for (const p of partes.slice(0, -1)) o = (o[p] ??= {});
  o[partes.at(-1)] = valor;
}
function leerCampo(el) {
  if (el.type === "checkbox") return el.checked;
  const v = el.value.trim();
  if ("lista" in el.dataset) return v.split(/[,\n]/).map((s) => s.trim()).filter(Boolean);
  if ("pasos" in el.dataset) return v.split("\n").map((s) => s.trim()).filter(Boolean).map((descripcion) => ({ descripcion }));
  if (el.type === "number") return v === "" ? null : Number(v);
  if (el.type === "date") return v === "" ? null : v;
  return v;
}
function leerFormulario() {
  const datos = {};
  for (const el of $$("[name]", form)) if (!el.closest("[data-solo].oculto, [data-si].oculto")) poner(datos, el.name, leerCampo(el));
  datos.categorias = $$("#categorias input:checked").map((c) => c.value);
  datos.informes = $$("#informes .informe").map((caja) => {
    const inf = {};
    for (const el of $$("[data-i]", caja)) {
      let v = leerCampo(el);
      if (el.dataset.i === "conforme") v = v === "" ? null : v === "true";
      inf[el.dataset.i] = v;
    }
    return inf;
  });
  return datos;
}
function escribirCampo(el, v) {
  if (v === null || v === undefined) return;
  if (el.type === "checkbox") el.checked = Boolean(v);
  else if ("lista" in el.dataset) el.value = Array.isArray(v) ? v.join(", ") : v;
  else if ("pasos" in el.dataset) el.value = Array.isArray(v) ? v.map((p) => p.descripcion).join("\n") : v;
  else el.value = v;
}
function aplicarPerfil(datos, prefijo = "") {
  for (const [k, v] of Object.entries(datos || {})) {
    const nombre = prefijo + k;
    if (k === "categorias" && Array.isArray(v)) {
      $$("#categorias input").forEach((c) => { c.checked = v.includes(c.value); });
    } else if (v && typeof v === "object" && !Array.isArray(v)) {
      aplicarPerfil(v, nombre + ".");
    } else {
      const el = form.elements[nombre];
      if (el && el.name) escribirCampo(el, v);
    }
  }
}
function limpiarErrores() {
  $$(".invalido", form).forEach((e) => e.classList.remove("invalido"));
  $$(".msj-campo", form).forEach((e) => e.remove());
}
function marcarErrores(campos) {
  let primero = null;
  for (const { campo, mensaje } of campos) {
    const el = form.elements[campo] || form.elements[campo.split(".").slice(0, 2).join(".")];
    if (!el || !el.classList) continue;
    el.classList.add("invalido");
    el.closest("label, fieldset")?.insertAdjacentHTML("beforeend", `<span class="msj-campo">${esc(mensaje)}</span>`);
    el.closest("details:not([open])")?.setAttribute("open", "");
    el.closest("details.bloque:not([open])")?.setAttribute("open", "");
    primero ??= el;
  }
  primero?.scrollIntoView({ block: "center", behavior: "smooth" });
  primero?.focus({ preventScroll: true });
}
function mostrarError(e, elEstado) {
  if (e.datos?.codigo === "campos") marcarErrores(e.datos.campos);
  estado(elEstado, e.message, "fallo");
}

// ------------------------------------------------------------------ inicio
async function iniciar() {
  OPC = await api("/api/opciones");
  for (const caja of $$(".contacto")) {
    caja.append($("#tpl-contacto").content.cloneNode(true));
    for (const el of $$("[data-c]", caja)) el.name = `${caja.dataset.prefijo}.${el.dataset.c}`;
    if ("obligatorio" in caja.dataset) {
      $('[data-c="organizacion"]', caja).closest("label").firstChild.after(Object.assign(document.createElement("span"), { className: "req", textContent: " *" }));
    }
  }
  $$("[data-roles]").forEach((s) => llenar(s, OPC.roles));
  form.elements.rol_propietario.value = "owner";
  $$("[data-restricciones]").forEach((s) => llenar(s, OPC.restricciones));
  llenar(form.elements.clasificacion_seguridad, OPC.clasificaciones);
  llenar(form.elements.estado, OPC.estados);
  llenar(form.elements.frecuencia_mantenimiento, OPC.frecuencias);
  form.elements.remuestreo.innerHTML = opcion("", "(no declarar)") + OPC.remuestreos.map((r) => opcion(r, r)).join("");
  $("#plantilla-licencia").insertAdjacentHTML("beforeend", Object.entries(OPC.licencias).map(([k, l]) => opcion(k, l.etiqueta)).join(""));
  $("#categorias").innerHTML = Object.entries(OPC.categorias).map(([v, t]) =>
    `<label class="casilla"><input type="checkbox" value="${v}"${v === "imageryBaseMapsEarthCover" ? " checked" : ""}> ${esc(t)}</label>`).join("");
  form.elements.departamento.innerHTML = opcion("", "Seleccione…") +
    OPC.departamentos.map((d) => opcion(d.codigo, `${d.codigo} · ${d.nombre.replace(/^(de|del) /, "")}`)).join("");

  llenar(form.elements.tipo_imagen, OPC.productos.gdb.tipos_imagen);
  form.elements.tipo_imagen.value = "aerea";
  llenar(form.elements.modo_captura, OPC.productos.gdb.modos_captura);
  form.elements.limitacion_uso.value = OPC.productos.gdb.limitacion_uso;
  $("#lista-sensores").innerHTML = OPC.sensores.map((s) => `<option value="${esc(s)}">`).join("");
  $("#lista-escalas").innerHTML = OPC.productos.gdb.escalas.map((e) => `<option value="${e}">`).join("");

  const perfil = await api("/api/perfil");
  aplicarPerfil(perfil.datos);
  aplicarProducto();
  if (Object.keys(perfil.datos).length) estado($("#estado"), "Perfil de la organización cargado.");
}

// ------------------------------------------------------------------ producto
// Muestra solo los campos del producto elegido y cambia los valores por defecto que dependen de él.
const iguales = (a, b) => a.length === b.length && a.every((v) => b.includes(v));
function aplicarProducto() {
  const p = producto(), t = TEXTOS_PRODUCTO[p], def = OPC.productos[p], todos = Object.values(OPC.productos);
  $$("[data-solo]").forEach((el) => el.classList.toggle("oculto", !el.dataset.solo.split(" ").includes(p)));
  if (t.raster) $("#rotulo-raster").textContent = t.raster;
  $("#rotulo-fecha").textContent = t.fecha;
  aplicarUbicacion();
  form.elements.escala.placeholder = t.escala;
  form.elements.titulo.placeholder = t.titulo;
  form.elements.resumen.placeholder = t.resumen;
  // Solo se reemplaza lo que sigue siendo un valor por defecto de otro producto: lo escrito a mano se respeta.
  const claves = leerCampo(form.elements.palabras_clave);
  if (!claves.length || todos.some((o) => iguales(claves, o.palabras_clave))) form.elements.palabras_clave.value = def.palabras_clave.join(", ");
  const cats = $$("#categorias input:checked").map((c) => c.value);
  if (!cats.length || todos.some((o) => iguales(cats, o.categorias))) $$("#categorias input").forEach((c) => { c.checked = def.categorias.includes(c.value); });
  const prop = form.elements.proposito.value.trim();
  if (!prop || todos.some((o) => o.proposito === prop)) form.elements.proposito.value = def.proposito;
  const fmt = form.elements.formato_nombre.value.trim();
  if (!fmt || todos.some((o) => o.formato === fmt)) form.elements.formato_nombre.value = def.formato;
  form.elements.formato_nombre.placeholder = p === "gdb" ? "según el archivo (File Geodatabase o GeoPackage)" : "";
  $("#btn-proposito").classList.toggle("oculto", p !== "orto");
  $("#analisis").classList.add("oculto"); $("#resultado").classList.add("oculto"); estado($("#estado-analisis"), "");
  limpiarErrores();
}
$$('input[name="producto"]').forEach((r) => r.addEventListener("change", aplicarProducto));

// ------------------------------------------------------------------ ubicación municipal o de proyecto
const esProyecto = () => $("#tipo-ubicacion").value === "proyecto";
function aplicarUbicacion() {
  $$("[data-si]").forEach((el) => el.classList.toggle("oculto", el.dataset.si === "proyecto" && !esProyecto()));
  form.elements.nombre_producto.placeholder = esProyecto() ? "el nombre del archivo" : TEXTOS_PRODUCTO[producto()].nombre;
}
$("#tipo-ubicacion").addEventListener("change", () => { aplicarUbicacion(); if (ultimoAnalisis) pintarAnalisis(ultimoAnalisis); });

// ------------------------------------------------------------------ DIVIPOLA
form.elements.departamento.addEventListener("change", async (e) => {
  const mun = form.elements.municipio, cp = form.elements.centro_poblado;
  mun.innerHTML = opcion("", "(todo el departamento)"); cp.innerHTML = opcion("", "(todo el municipio)");
  if (!e.target.value) return;
  const lista = await api(`/api/divipola/municipios?depto=${encodeURIComponent(e.target.value)}`);
  mun.insertAdjacentHTML("beforeend", lista.map((m) => opcion(m.codigo, `${m.codigo} · ${m.nombre}`)).join(""));
});
form.elements.municipio.addEventListener("change", async (e) => {
  const cp = form.elements.centro_poblado;
  cp.innerHTML = opcion("", "(todo el municipio)");
  if (!e.target.value) return;
  const lista = await api(`/api/divipola/centros?mpio=${encodeURIComponent(e.target.value)}`);
  cp.insertAdjacentHTML("beforeend", lista.map((c) => opcion(c.codigo, `${c.codigo} · ${c.nombre}${c.cabecera ? " (cabecera municipal)" : ""}`)).join(""));
});

// ------------------------------------------------------------------ análisis de archivos
function tarjeta(titulo, filas, avisos = [], fallo = null) {
  const cuerpo = fallo ? `<p class="fallo">${esc(fallo)}</p>` :
    `<dl>${filas.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${v}</dd>`).join("")}</dl>` +
    avisos.map((a) => `<p class="aviso">${esc(a)}</p>`).join("");
  return `<div class="tarjeta"><h3>${esc(titulo)}</h3>${cuerpo}</div>`;
}
// En una ubicación de tipo proyecto el sistema local no es un defecto: esos avisos no se muestran.
const avisosUtiles = (lista) => (lista || []).filter((t) => !esProyecto() || !/se esperaba EPSG|se reproyectó para calcular/.test(t));
function pintarAnalisis(a) {
  const caja = $("#analisis");
  let html = "";
  if (a.raster || a.errores.raster) {
    const r = a.raster;
    html += tarjeta(producto() === "mdt" ? "Modelo digital de terreno" : "Ortoimagen", r ? [
      producto() === "mdt" ? ["Malla", r.crs_proyectado ? `${num(r.gsd_cm / 100, 2)} m` : "no aplica (grados)"]
        : ["GSD", r.crs_proyectado ? `${num(r.gsd_cm, r.gsd_cm < 10 ? 2 : 1)} cm` : "no aplica (grados)"],
      ["Dimensiones", `${r.columnas.toLocaleString("es-CO")} × ${r.filas.toLocaleString("es-CO")} px (${num(r.megapixeles, 1)} MP)`],
      ["Bandas", r.bandas.map((b) => `${esc(b.nombre)} (${b.bits} bits)`).join(", ")],
      ["Sistema de referencia", `${esc(r.crs_nombre)}${r.epsg ? ` · EPSG:${r.epsg}` : " · sistema local, sin código EPSG"}`],
      ...(r.crs_descripcion ? [["Parámetros", esc(r.crs_descripcion)]] : []),
      ["Esquina sup. izq.", `${num(r.esquinas[0][0], 3)} E, ${num(r.esquinas[0][1], 3)} N`],
      ["Esquina inf. der.", `${num(r.esquinas[2][0], 3)} E, ${num(r.esquinas[2][1], 3)} N`],
      ["Compresión", r.compresion ? `${esc(r.compresion.toUpperCase())}${r.compresion_con_perdida ? " (con pérdida)" : " (sin pérdida)"}` : "ninguna"],
      ["Vistas reducidas", r.vistas_reducidas.length ? r.vistas_reducidas.map((v) => `1:${v}`).join(", ") : "no tiene"],
      ["Tamaño", `${num(r.tamano_mb, 1)} MB`],
    ] : [], avisosUtiles(r?.advertencias), a.errores.raster);
  }
  if (a.gdb || a.errores.gdb) {
    const g = a.gdb;
    const conGeometria = g ? g.capas.filter((c) => c.geometria) : [];
    html += tarjeta("Base de datos vectorial", g ? [
      ["Formato", esc(g.formato)],
      ["Capas", `${conGeometria.length} con geometría`],
      ["Entidades", Number(g.entidades).toLocaleString("es-CO")],
      ["Sistema de referencia", `${esc(g.crs_nombre)}${g.epsg ? ` · EPSG:${g.epsg}` : ""}`],
      ["Escala del nombre", g.escala_del_nombre ? `1:${Number(g.escala_del_nombre).toLocaleString("es-CO")}` : "no se deduce: indíquela"],
      ["Tamaño", `${num(g.tamano_mb, 1)} MB`],
    ] : [], avisosUtiles(g?.advertencias), a.errores.gdb);
  }
  if (a.limite || a.errores.limite) {
    const l = a.limite;
    html += tarjeta("Límite del proyecto", l ? [
      ["Área", `${num(l.area_ha)} ha`],
      ...(l.area_nativa_ha && !l.epsg ? [["Área en su sistema", `${num(l.area_nativa_ha)} ha (la que se usa si la ubicación es un proyecto)`]] : []),
      ["Área geodésica", `${num(l.area_geodesica_ha)} ha`],
      ["Polígonos", l.entidades],
      ["Sistema de referencia", l.epsg ? `EPSG:${l.epsg}` : "sistema local, sin código EPSG"],
      ["Oeste / Este", `${l.oeste.toFixed(6)}° / ${l.este.toFixed(6)}°`],
      ["Sur / Norte", `${l.sur.toFixed(6)}° / ${l.norte.toFixed(6)}°`],
    ] : [], avisosUtiles(l?.advertencias), a.errores.limite);
  }
  caja.innerHTML = html;
  caja.classList.toggle("oculto", !html);

  const selCapa = form.elements.capa_limite;
  const anterior = selCapa.value;
  selCapa.innerHTML = a.capas.map((c) => opcion(c, c)).join("");
  if (a.capas.includes(anterior)) selCapa.value = anterior;
  $("#campo-capa").classList.toggle("oculto", a.capas.length < 2);

  if (a.raster) {
    form.elements.nombres_bandas.placeholder = a.raster.bandas.map((b) => b.nombre).join(", ");
    $("#aviso-miniatura").textContent = a.raster.miniatura_lenta
      ? `Atención: la imagen tiene ${num(a.raster.megapixeles, 0)} megapíxeles y no tiene vistas reducidas (overviews); generar la miniatura obliga a leerla completa y puede tardar varios minutos.`
      : (a.raster.vistas_reducidas.length ? "La imagen tiene vistas reducidas: la miniatura se genera al instante." : "");
  }
}
async function analizar() {
  const boton = $("#btn-analizar"), est = $("#estado-analisis");
  const d = leerFormulario();
  if (!d.raster && !d.gdb && !d.limite) { estado(est, "Indique la ruta del producto o del límite.", "fallo"); return null; }
  ocupado(boton, true); estado(est, d.gdb ? "Leyendo las capas de la base de datos (puede tardar unos segundos)…" : "Leyendo cabeceras…");
  try {
    ultimoAnalisis = await api("/api/analizar", { raster: d.raster || "", gdb: d.gdb || "", limite: d.limite, capa_limite: d.capa_limite });
    pintarAnalisis(ultimoAnalisis);
    const fallos = Object.keys(ultimoAnalisis.errores).length;
    estado(est, fallos ? "Revise los errores señalados." : "Archivos leídos correctamente.", fallos ? "fallo" : "tenue");
    return ultimoAnalisis;
  } catch (e) { estado(est, e.message, "fallo"); return null; } finally { ocupado(boton, false); }
}
$("#btn-analizar").addEventListener("click", analizar);
form.elements.capa_limite.addEventListener("change", analizar);

// ------------------------------------------------------------------ textos propuestos
$("#btn-proponer").addEventListener("click", async (e) => {
  limpiarErrores(); ocupado(e.target, true); estado($("#estado"), "Calculando…");
  try {
    const p = await api(`${API_PRODUCTO[producto()]}/proponer`, leerFormulario());
    form.elements.nombre_producto.value = p.nombre;
    form.elements.titulo.value = p.titulo;
    form.elements.resumen.value = p.resumen;
    form.elements.declaracion_calidad.value ||= p.declaracion;
    if (p.proposito && esProyecto()) form.elements.proposito.value = p.proposito;
    if (p.nombres_bandas && producto() === "orto" && !form.elements.nombres_bandas.value) form.elements.nombres_bandas.value = p.nombres_bandas.join(", ");
    estado($("#estado"), `Textos propuestos${p.escala ? ` (escala aplicable ${p.escala})` : ""}. Puede editarlos antes de generar.`);
  } catch (err) { mostrarError(err, $("#estado")); } finally { ocupado(e.target, false); }
});
$("#btn-proposito").addEventListener("click", () => { form.elements.proposito.value = OPC.proposito_toolbox; });
$("#plantilla-licencia").addEventListener("change", (e) => {
  const l = OPC.licencias[e.target.value];
  if (!l) return;
  const org = form.elements["organizacion.organizacion"].value.trim() || "la organización productora";
  form.elements.licencia.value = l.texto.replace("{organizacion}", org);
  form.elements.restriccion_acceso.value = l.acceso;
  form.elements.restriccion_uso.value = l.uso;
});

// ------------------------------------------------------------------ informes de calidad
function agregarInforme(datos = {}) {
  const nodo = $("#tpl-informe").content.cloneNode(true);
  const caja = $(".informe", nodo);
  llenar($('[data-i="tipo"]', caja), OPC.tipos_informe);
  llenar($('[data-i="metodo_tipo"]', caja), OPC.metodos_evaluacion);
  for (const [k, v] of Object.entries(datos)) { const el = $(`[data-i="${k}"]`, caja); if (el && v !== null) el.value = String(v); }
  $("[data-quitar]", caja).addEventListener("click", () => caja.remove());
  $("#informes").append(nodo);
}
$("#btn-informe").addEventListener("click", () => agregarInforme());

// ------------------------------------------------------------------ perfil
$("#btn-perfil").addEventListener("click", async (e) => {
  ocupado(e.target, true);
  try {
    const datos = leerFormulario();
    // Lo que depende del producto solo se guarda desde la ortoimagen, que es el producto con que abre la aplicación.
    if (producto() !== "orto") for (const k of ["palabras_clave", "categorias", "proposito", "formato_nombre"]) delete datos[k];
    const r = await api("/api/perfil", datos, "PUT");
    estado($("#estado"), `Perfil guardado en ${r.ruta}`);
  } catch (err) { estado($("#estado"), err.message, "fallo"); } finally { ocupado(e.target, false); }
});

// ------------------------------------------------------------------ resultado
function pintarReporte(rep) {
  const sello = rep.valido
    ? `<span class="sello ok">✔ Válido · ISO 19139</span>`
    : `<span class="sello mal">✘ No válido · ${rep.errores} error${rep.errores === 1 ? "" : "es"}</span>`;
  const detalle = `XSD: ${rep.valido_xsd ? "conforme" : "con errores"} · ${rep.errores} errores · ${rep.advertencias} advertencias`;
  const filas = rep.hallazgos.map((h) => `<tr><td><span class="etq ${h.nivel}">${h.nivel}</span></td><td>${esc(h.origen)}</td>
    <td>${h.linea ?? ""}</td><td>${esc(h.mensaje)}${h.ruta ? `<div class="ruta-xml">${esc(h.ruta)}</div>` : ""}</td></tr>`).join("");
  const tabla = rep.hallazgos.length
    ? `<table class="hallazgos"><thead><tr><th>Nivel</th><th>Origen</th><th>Línea</th><th>Detalle</th></tr></thead><tbody>${filas}</tbody></table>`
    : `<p class="tenue">Sin errores ni advertencias: cumple los XSD oficiales, las listas de códigos y las reglas condicionales de ISO 19115.</p>`;
  return `<div class="veredicto">${sello}<span class="tenue">${detalle}</span></div>${tabla}`;
}
// Editor del XML: validar, guardar cambios y generar solo el PDF. Lo usan el resultado y «Abrir un XML».
function montarEditor(caja, r, raster) {
  caja.innerHTML = `<details open class="editor"><summary>Ver y modificar el XML</summary>
      <textarea class="xml" spellcheck="false" aria-label="XML del metadato"></textarea>
      <div class="acciones-linea">
        <button type="button" class="sec" data-a="validar">Validar</button>
        <button type="button" class="sec" data-a="guardar" disabled>Guardar cambios</button>
        <button type="button" data-a="pdf">Generar solo el PDF</button>
        <a class="boton sec oculto" target="_blank" rel="noopener" data-a="ver">Ver PDF</a>
        <button type="button" class="sec" data-a="copiar">Copiar XML</button>
        <span class="tenue" data-a="estado"></span></div>
      <div class="reporte-editor"></div></details>`;
  const area = $("textarea", caja), est = $('[data-a="estado"]', caja), rep = $(".reporte-editor", caja);
  const b = (a) => $(`[data-a="${a}"]`, caja);
  let guardado = r.xml;
  area.value = r.xml;
  const verPdf = (ruta) => {
    b("ver").href = `/api/pdf?ruta=${encodeURIComponent(ruta)}&t=${Date.now()}`;
    b("ver").classList.remove("oculto");
  };
  if (r.ruta_pdf) verPdf(r.ruta_pdf);
  const pendiente = () => area.value !== guardado;
  area.addEventListener("input", () => {
    b("guardar").disabled = !pendiente();
    estado(est, pendiente() ? "Hay cambios sin guardar." : "");
  });
  const accion = async (boton, texto, f) => {
    ocupado(boton, true); estado(est, texto);
    try { await f(); } catch (e) { estado(est, e.message, "fallo"); } finally { ocupado(boton, false); b("guardar").disabled = !pendiente(); }
  };
  b("validar").addEventListener("click", (e) => accion(e.target, "Validando…", async () => {
    const v = await api("/api/validar", { contenido: area.value });
    rep.innerHTML = pintarReporte(v);
    estado(est, pendiente() ? "Validado sin guardar." : "");
  }));
  const guardar = async () => {
    const g = await api("/api/xml/guardar", { ruta: r.ruta_xml, contenido: area.value });
    guardado = area.value;
    rep.innerHTML = pintarReporte(g.reporte);
    estado(est, "Cambios guardados. El PDF anterior, si existe, no se actualiza hasta generarlo de nuevo.");
  };
  b("guardar").addEventListener("click", (e) => accion(e.target, "Guardando…", guardar));
  b("pdf").addEventListener("click", (e) => accion(e.target, "Generando el PDF…", async () => {
    if (pendiente()) {
      if (!confirm("Hay cambios sin guardar en el XML.\n\n¿Guardarlos y generar el PDF con ellos?")) return estado(est, "Hay cambios sin guardar.");
      await guardar();
    }
    const p = await api("/api/xml/pdf", { ruta: r.ruta_xml, raster: (typeof raster === "function" ? raster() : raster) || "" });
    verPdf(p.ruta_pdf);
    estado(est, `PDF generado: ${p.ruta_pdf}${p.advertencias.length ? " — " + p.advertencias.join(" ") : ""}`);
  }));
  b("copiar").addEventListener("click", async (e) => { await navigator.clipboard.writeText(area.value); e.target.textContent = "Copiado"; });
}
function pintarResultado(r) {
  const caja = $("#resultado");
  const avisos = r.advertencias.map((a) => `<p class="aviso">${esc(a)}</p>`).join("");
  const mini = r.ruta_miniatura ? `<img class="mini" alt="Miniatura de la ortoimagen" src="/api/miniatura?ruta=${encodeURIComponent(r.ruta_miniatura)}&t=${Date.now()}">` : "";
  caja.innerHTML = `<h2>Metadato generado</h2>
    <div class="dos-col"><div>
      <p class="rutas">${esc(r.ruta_xml)}${r.ruta_miniatura ? `<br>${esc(r.ruta_miniatura)}` : ""}${r.ruta_pdf ? `<br>${esc(r.ruta_pdf)}` : ""}</p>
      ${pintarReporte(r.reporte)}${avisos}
      <div class="acciones-linea"><button type="button" class="sec" id="btn-abrir">Abrir carpeta de salida</button></div>
    </div>${mini}</div>
    <div class="caja-editor"></div>`;
  const raster = (producto() === "gdb" ? form.elements.gdb : form.elements.raster).value.trim();
  montarEditor($(".caja-editor", caja), r, raster);
  $("#btn-abrir").addEventListener("click", () => api("/api/abrir", { ruta: r.ruta_xml }).catch((e) => alert(e.message)));
  caja.classList.remove("oculto");
  caja.scrollIntoView({ behavior: "smooth", block: "start" });
}
async function generar(forzar = false) {
  const boton = $("#btn-generar"), est = $("#estado");
  limpiarErrores(); ocupado(boton, true); estado(est, "Generando y validando…");
  const datos = leerFormulario();
  datos.forzar_miniatura = forzar;
  if (esProyecto() && !datos.proyecto) {
    marcarErrores([{ campo: "proyecto", mensaje: "Escriba el sitio o nombre del proyecto, o cambie el tipo de ubicación a municipal." }]);
    estado(est, "Falta el sitio o nombre del proyecto.", "fallo"); ocupado(boton, false); return;
  }
  try {
    const r = await api(`${API_PRODUCTO[producto()]}/generar`, datos);
    pintarResultado(r);
    estado(est, r.reporte.valido ? "Metadato generado y válido." : "Metadato generado con errores de validación.", r.reporte.valido ? "tenue" : "fallo");
  } catch (e) {
    if (e.datos?.codigo === "miniatura") {
      ocupado(boton, false);
      if (confirm(`${e.message}\n\n¿Generar la miniatura de todos modos?\n(Cancelar genera el metadato sin miniatura.)`)) return generar(true);
      form.elements.miniatura.checked = false;
      return generar(false);
    }
    mostrarError(e, est);
  } finally { ocupado(boton, false); }
}
form.addEventListener("submit", (e) => { e.preventDefault(); generar(); });

// ------------------------------------------------------------------ validar XML existente
$("#btn-validar").addEventListener("click", async (e) => {
  const est = $("#estado-validar"), caja = $("#resultado-validar");
  ocupado(e.target, true); estado(est, "Validando…");
  try {
    const r = await api("/api/xml/leer", { ruta: $("#ruta-xml").value.trim() });
    caja.innerHTML = `<h2>Resultado de la validación</h2><p class="rutas">${esc(r.ruta_xml)}</p>${pintarReporte(r.reporte)}<div class="caja-editor"></div>`;
    montarEditor($(".caja-editor", caja), r, () => $("#raster-xml").value.trim());
    caja.classList.remove("oculto"); estado(est, "");
  } catch (err) { estado(est, err.message, "fallo"); caja.classList.add("oculto"); } finally { ocupado(e.target, false); }
});
$$(".pestanas button").forEach((b) => b.addEventListener("click", () => {
  $$(".pestanas button").forEach((x) => x.setAttribute("aria-selected", String(x === b)));
  $$(".vista").forEach((v) => v.classList.toggle("oculto", v.id !== `vista-${b.dataset.vista}`));
}));

// ------------------------------------------------------------------ explorador de archivos
const dlg = $("#explorador");
let exp = { tipo: "raster", destino: null };
const TITULOS = { raster: "Seleccionar la ortoimagen (GeoTIFF)", limite: "Seleccionar el polígono límite", carpeta: "Seleccionar la carpeta de salida", xml: "Seleccionar un archivo XML",
  gdb: "Seleccionar la base de datos vectorial (.gdb o .gpkg)", insumo: "Seleccionar la ortoimagen, el MDT o la GDB" };
const tamano = (b) => b == null ? "" : b > 1073741824 ? `${num(b / 1073741824, 1)} GB` : b > 1048576 ? `${num(b / 1048576, 1)} MB` : `${num(b / 1024, 0)} KB`;
function elegir(ruta) {
  exp.destino.value = ruta;
  dlg.close();
  exp.destino.dispatchEvent(new Event("change", { bubbles: true }));
}
async function navegar(ruta) {
  const lista = $("#exp-lista");
  try {
    const d = await api(`/api/explorar?tipo=${exp.tipo}&ruta=${encodeURIComponent(ruta)}`);
    $("#exp-ruta").value = d.ruta;
    $("#exp-subir").dataset.ruta = d.padre ?? "";
    $("#exp-subir").disabled = d.padre === null;
    lista.innerHTML = "";
    const item = (texto, derecha, clase, alHacerClic) => {
      const li = document.createElement("li"), b = document.createElement("button");
      b.type = "button"; b.className = clase;
      b.innerHTML = `<span>${esc(texto)}</span><span class="tenue">${esc(derecha)}</span>`;
      b.addEventListener("click", alHacerClic); li.append(b); lista.append(li);
    };
    for (const a of d.accesos) item(`★ ${a.nombre}`, a.ruta, "", () => navegar(a.ruta));
    for (const c of d.carpetas) item(`📁 ${c.nombre}`, "", "", () => navegar(c.ruta));
    for (const a of d.archivos) item(a.nombre, tamano(a.tamano), "archivo", () => elegir(a.ruta));
    if (!lista.children.length) lista.innerHTML = `<li class="vacio">No hay ${exp.tipo === "carpeta" ? "subcarpetas" : "archivos compatibles"} aquí.</li>`;
    $("#exp-elegir").classList.toggle("oculto", exp.tipo !== "carpeta" || !d.ruta);
    $("#exp-aviso").textContent = "";
  } catch (e) { $("#exp-aviso").textContent = e.message; }
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-examinar]");
  if (!b) return;
  exp = { tipo: b.dataset.examinar, destino: b.dataset.para.startsWith("#") ? $(b.dataset.para) : form.elements[b.dataset.para] };
  $("#exp-titulo").textContent = TITULOS[exp.tipo];
  dlg.showModal();
  const actual = exp.destino.value.trim() || form.elements.raster.value.trim() || OPC.carpeta_inicial;
  navegar(actual).then(() => { if ($("#exp-aviso").textContent) navegar(OPC.carpeta_inicial); });
});
$("#exp-subir").addEventListener("click", (e) => navegar(e.currentTarget.dataset.ruta));
$("#exp-ir").addEventListener("click", () => navegar($("#exp-ruta").value.trim()));
$("#exp-ruta").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); navegar(e.target.value.trim()); } });
$("#exp-elegir").addEventListener("click", () => elegir($("#exp-ruta").value));
for (const nombre of ["raster", "gdb", "limite"]) form.elements[nombre].addEventListener("change", analizar);

iniciar().catch((e) => estado($("#estado"), `No se pudo iniciar la interfaz: ${e.message}`, "fallo"));

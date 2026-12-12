import React, {useCallback, useEffect, useRef, useState} from "react";
import {createRoot} from "react-dom/client";
import {agruparEventos, describirComando, etiquetaRespuesta, observacion} from "./eventos.mjs";
import {separarNumeroSms, componerNumeroSms, validarNumeroSms, puertosAtDisponibles} from "./numero_sms.mjs";
import {redesEnsayo, etiquetasRed, normalizarOpciones, seleccionarPuerto, mensajeValidez, enfocarError} from "./formulario.mjs";
import SmsDestination from "./destino_sms.jsx";
import logo from "./ohm.png";
import "./panel.css";

const services = {sms: "SMS", ping: "Ping ICMP", http: "HTTP GET", celdas: "Observación de celdas"};
const cellColumns = {role: "Función", operator: "Operador", technology: "Tecnología", plmn: "PLMN", tac: "TAC", tai: "TAI", eci: "ECI", pci: "PCI", earfcn: "EARFCN", rsrp: "RSRP", rsrq: "RSRQ"};
const statuses = {connecting: "Comprobando placa", running: "En ejecución", passed: "Correcto", failed: "Fallido", uncertain: "Incierto"};
const trialStatus = run => run.service === "celdas" && run.status === "passed"
  ? "Observación completada" : (statuses[run.status] ?? run.status);
const clock = value => new Date(value).toLocaleTimeString("es", {hour: "2-digit", minute: "2-digit", second: "2-digit"});
const dateTime = value => new Date(value).toLocaleString("es", {dateStyle: "short", timeStyle: "medium"});

async function api(path, payload) {
  const request = payload === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload)
  };
  let response;
  try { response = await fetch("/api/" + path, {...request, cache: "no-store"}); }
  catch { throw new Error("Sin conexión con el panel local."); }
  let data;
  try { data = await response.json(); }
  catch { throw new Error("El panel local devolvió una respuesta incompleta."); }
  if (!response.ok) {
    const error = new Error(data.error || "No se pudo completar la petición.");
    error.status = response.status;
    error.field = data.field;
    error.fields = data.errors;
    throw error;
  }
  return data;
}

function Field({title, error, multiline, ...props}) {
  const Control = multiline ? "textarea" : "input";
  return <label className={"field"+(multiline ? " wide" : "")}><span>{title}</span>
    <Control {...props} aria-invalid={!!error} aria-describedby={error ? props.id+"-error" : undefined}/>
    {error && <small id={props.id+"-error"} className="field-error" role="alert">{error}</small>}</label>;
}

function Choice({title, items, value, onChange, name, error, ...props}) {
  return <label className="field"><span>{title}</span>
    <select {...props} id={name} name={name} value={value} onChange={e => onChange(e.target.value)}
      aria-invalid={!!error} aria-describedby={error ? name+"-error" : undefined}>
      {Object.entries(items).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select>{error && <small id={name+"-error"} className="field-error" role="alert">{error}</small>}</label>;
}

function Fields({opts, change, ports, portsLoaded, refresh, portInfo, baudRates, phone, changePhone, phoneAttempted, errors}) {
  const cells = opts.servicio === "celdas";
  const select = (key, title, items) => <Choice name={key} title={title} items={items} value={opts[key]} error={errors[key]} onChange={val => change(key,val)}/>;
  const input = (key, title, props={}) => <Field name={key} id={key} title={title} value={opts[key] ?? ""} error={errors[key]} autoComplete="off" {...props}
    onChange={e => change(key, e.target.type === "number" && e.target.value !== "" ? e.target.valueAsNumber : e.target.value)}/>;
  const num = (key, title, min, max, step=1) => input(key,title,{type:"number",min,max,step,required:true});
  return <>
    <div className="group"><h3>Conexión</h3>
      <div className="fields">
        {cells ? <p className="hint wide">Tecnología y operador se detectan durante la observación.</p> : select("red","Preferencia de red",redesEnsayo)}
        <label className="field"><span>Velocidad del puerto (baud)</span>
          <select name="baudios" id="baudios" value={opts.baudios} aria-invalid={!!errors.baudios}
            aria-describedby={errors.baudios ? "baud-help baudios-error" : "baud-help"} onChange={e => change("baudios", Number(e.target.value))}>
            {baudRates.map(rate => <option key={rate} value={rate}>{rate}</option>)}
          </select>{errors.baudios && <small id="baudios-error" className="field-error" role="alert">{errors.baudios}</small>}</label>
        <p className="hint wide" id="baud-help">En UART, emisor y receptor deben usar la misma velocidad.</p>
        <div className="wide port-line"><label className="field"><span>Puerto AT</span>
          <select name="puerto" id="puerto" value={opts.puerto ?? ""} aria-invalid={!!errors.puerto}
            aria-describedby={errors.puerto ? "puerto-error" : undefined} onChange={e => change("puerto", e.target.value || null)}>
            {(!portsLoaded || ports.length !== 1) && <option value="" disabled>
              {!portsLoaded ? "Buscando puertos…" : ports.length ? "Selecciona un puerto AT" : "Sin candidatos AT SIMCom"}
            </option>}
            {ports.map(p => <option key={p.puerto} value={p.puerto}>{p.puerto} · {p.descripcion}</option>)}
          </select>{errors.puerto && <small id="puerto-error" className="field-error" role="alert">{errors.puerto}</small>}</label>
          <button className="light" type="button" onClick={refresh}>Buscar puertos</button>
        </div>
        {portInfo && <p className="hint wide" role="status">{portInfo}</p>}
      </div>
    </div>
    {opts.servicio === "sms" && <div className="group"><h3>Mensaje de prueba</h3>
      <div className="fields">
        <SmsDestination campos={phone} change={changePhone} attempted={phoneAttempted} serverError={errors.destino_sms}/>
        {select("tipo_demo","Tipo de muestra",{telemetria:"Telemetría",texto:"Texto"})}
        <Choice name="cantidad_sms" title="Cantidad de SMS" items={{1:"1 SMS",2:"2 SMS",3:"3 SMS",4:"4 SMS",5:"5 SMS"}}
          value={opts.cantidad_sms ?? 1} error={errors.cantidad_sms} onChange={value=>change("cantidad_sms",Number(value))}/>
        {opts.tipo_demo === "texto" && input("texto_demo","Texto de la muestra",{required:true,multiline:true,rows:1,
          error: !String(opts.texto_demo ?? "").trim() ? "Escribe el texto de la muestra." : errors.texto_demo})}
        {opts.tipo_demo === "telemetria" && <>
          {num("rpm","Revoluciones (rpm)",0)}{num("temperatura_c","Temperatura (°C)",undefined,undefined,"any")}
          {num("bateria_v","Batería (V)",0,undefined,"any")}{num("velocidad_kmh","Velocidad (km/h)",0,undefined,"any")}
        </>}
      </div></div>}
    {(opts.servicio === "ping" || opts.servicio === "http") && <>
      <div className="group"><h3>Datos móviles</h3><div className="fields">
        {select("perfil_datos","SIM / perfil de datos",{actual:"Perfil actual del CID 1",brco:"BRCO · m2m.business",movistar:"Movistar Perú · PAP",personalizado:"APN personalizado"})}
        {opts.perfil_datos === "personalizado" && <>
          {input("apn_personalizado","APN",{maxLength:100})}
          {select("autenticacion","Autenticación",{ninguna:"Sin autenticación",pap:"PAP",chap:"CHAP"})}
          {opts.autenticacion !== "ninguna" && <>{input("usuario_apn","Usuario APN")}{input("clave_apn","Clave APN",{type:"password"})}</>}
        </>}
        {opts.perfil_datos !== "actual" && <p className="hint wide">Al ejecutar en la placa, el perfil elegido puede quedar guardado en el CID 1.</p>}
      </div></div>
      <div className="group"><h3>{services[opts.servicio]}</h3><div className="fields">
        {opts.servicio === "ping" ? <>{input("destino_ping","IPv4 de destino",{required:true})}{num("bytes_ping","Carga útil (bytes)",4,188)}</> :
          <>{input("url_http","URL HTTP",{required:true,type:"url"})}{num("estado_http","Estado HTTP esperado",200,299)}</>}
      </div></div>
    </>}
    {!cells && <details className="timings"><summary>Tiempos de espera</summary><div className="fields">
      {num("espera_registro",opts.servicio === "sms" ? "Registro celular (s)" : "Registro y conexión IP (s)",1,300)}
      {opts.servicio === "sms" && <>{num("espera_prompt_sms","Prompt de escritura (s)",1,60)}{num("espera_envio_sms","Confirmación SMS (s)",1,120)}</>}
      {opts.servicio === "ping" && num("tiempo_ping_ms","Respuesta del eco (ms)",10000,100000)}
      {opts.servicio === "http" && <>{num("conexion_http","Conexión HTTP (s)",20,120)}{num("recepcion_http","Recepción HTTP (s)",2,120)}</>}
    </div></details>}
  </>;
}

function CellTable({cells}) {
  let columns = cells.some(cell => "lac" in cell || "cellId" in cell)
    ? {...cellColumns, lac: "LAC", cellId: "Cell ID"} : cellColumns;
  if (cells.some(cell => "operationMode" in cell)) columns = {...columns, operationMode: "Estado de radio"};
  return <section className="cell-report" aria-labelledby="cell-title">
    <h3 id="cell-title">Celdas reportadas por el módem</h3>
    <div className="cell-scroll" role="region" aria-label="Tabla de celdas con desplazamiento horizontal" tabIndex="0">
      <table aria-labelledby="cell-title" aria-describedby="cell-legend">
          <thead><tr>{Object.entries(columns).map(([key,label]) => <th key={key} scope="col">{label}</th>)}</tr></thead>
          <tbody>{cells.map((cell,i) => <tr key={i}>{Object.keys(columns).map(key => {
          const value = cell[key];
          return <td key={key}>{value === null || value === undefined || value === "" ? "—" : value}</td>;
        })}</tr>)}</tbody>
      </table>
    </div>
    <p className="hint" id="cell-legend">Autenticidad de las celdas no determinada. El guion indica que el módem omitió el dato.</p>
  </section>;
}

function CellReadings({run}) {
  const [selectedIndex, setSelectedIndex] = useState("");
  const observations = run.observations ?? [];
  const selected = selectedIndex === "" ? observations.at(-1) : observations[Number(selectedIndex)];
  const cells = selected?.cells ?? run.cells ?? [];
  const observedAt = selected?.time ?? run.observedAt;
  const count = run.observationCount ?? (observations.length || (cells.length ? 1 : 0));
  return <div className="cell-readings">
    <p className="reading-count">Lecturas registradas <strong>{count}</strong></p>
    {observations.length > 0 && <label className="field"><span>Lectura mostrada</span>
      <select value={selectedIndex} onChange={e => setSelectedIndex(e.target.value)}>
        <option value="">Última lectura</option>
        {observations.map((reading,i) => <option key={i} value={i}>
          Lectura {count - observations.length + i + 1} · {dateTime(reading.time)}
        </option>).reverse()}
      </select></label>}
    {observedAt && <p className="reading-time"><time dateTime={observedAt}>{dateTime(observedAt)}</time></p>}
    {selected?.detail && <p className="hint">{selected.detail}</p>}
    {cells.length > 0 ? <CellTable cells={cells}/> : observedAt && <p className="hint">La lectura seleccionada no contiene celdas.</p>}
  </div>;
}

function RunHeading({run}) {
  return <><div className="run-title"><strong>{services[run.service] ?? run.service}</strong>
    <span className={"badge "+run.status}>{trialStatus(run)}</span></div>
    <p className="run-meta">Inicio · <time dateTime={run.started}>{dateTime(run.started)}</time>
      {run.service !== "celdas" && etiquetasRed[run.red] && <> · Red {etiquetasRed[run.red]}</>}</p></>;
}

function SmsProgress({run, detail = run.detail}) {
  if (run.service !== "sms" || !run.smsRequested) return null;
  const count = `${run.smsAccepted ?? 0} de ${run.smsRequested}`;
  // El informe final ya incorpora el conteo. Durante el envío puede faltar.
  if ([`SMS aceptados por la red: ${count}`, `SMS aceptados: ${count}`].some(text => detail?.includes(text))) return null;
  return <p className="reading-count">SMS aceptados por la red <strong>{count}</strong></p>;
}

function RunSummary({run, historyAvailable}) {
  if (!run) return <p className="empty">Aquí aparecerá el avance del ensayo cuando lo inicies.</p>;
  const active = run.status === "connecting" || run.status === "running";
  const cells = run.service === "celdas";
  const lastReading = cells && run.observations?.at(-1);
  const time = run.observedAt ?? lastReading?.time;
  const latestProgress = active && !cells ? run.events?.findLast(e =>
    ["TX", "ESPERA", "SIM", "REGISTRO", "PERFIL", "CONFIG", "DATOS", "SMS_PROGRESO", "SMS_ACEPTADO"].includes(e.event)) : null;
  const detail = latestProgress
    ? latestProgress.event === "TX" ? describirComando(latestProgress.detail, run.service).significado
      : latestProgress.detail : run.detail;
  return <div className="result">
    <RunHeading run={run}/>
    <p className="result-detail">{detail}</p>
    <SmsProgress run={run} detail={detail}/>
    {cells && run.status !== "connecting" && <dl className="reading-stats">
      <div><dt>Lecturas registradas</dt><dd>{run.observationCount ?? 0}</dd></div>
      <div><dt>Última lectura</dt><dd>{time ? <time dateTime={time}>{clock(time)}</time> : "Pendiente"}</dd></div>
    </dl>}
    {cells && active && lastReading?.detail && <p className="hint">{lastReading.detail}</p>}
    {!active && historyAvailable && <a className="nav-button" href={historyLink(1,run.id)}>Ver detalle en el historial</a>}
  </div>;
}

function Responses({entries}) {
  if (!entries.length) return null;
  return <ul className="responses">{entries.map((ev,i) => <li key={i}>
    <time dateTime={ev.time}>{clock(ev.time)}</time>
    <div><span>{etiquetaRespuesta(ev.detail, ev.transient === true)}</span><code>{ev.detail}</code></div>
  </li>)}</ul>;
}

function EventRows({rows}) {
  return <ol className="event-rows">{rows.map((row,i) => {
    if (row.tipo === "continuacion") return <li key={i} className="event-item">
      <strong>{row.comando ? <>Respuesta de <code>{row.comando.evento.detail}</code></> : "Respuesta sin comando registrado"}</strong>
      <Responses entries={row.respuestas}/></li>;
    const ev = row.evento;
    return <li key={i} className={"event-item "+row.tipo}>
      <div className="event-heading"><strong>{row.tipo === "comando" ? <code>{ev.detail}</code> : row.titulo}</strong>
        <time dateTime={ev.time}>{clock(ev.time)}</time></div>
      <p>{row.significado ?? ev.detail}</p>
      {row.tipo === "comando" && <Responses entries={row.respuestas}/>}
    </li>;
  })}</ol>;
}

function ReadingEvents({rows}) {
  const batches = [];
  let pending = [];
  for (const row of rows) {
    pending.push(row);
    if (row.evento?.event === "CELDAS") {
      batches.push({rows: pending, time: row.evento.time});
      pending = [];
    }
  }
  return <div className="reading-events">{batches.map((batch,i) => <Disclosure key={i}
    title={<>Lectura {i+1} <span>· {clock(batch.time)}</span></>}>
    <EventRows rows={batch.rows}/>
  </Disclosure>)}
    {pending.length > 0 && <Disclosure title="Eventos sin lectura completada"><EventRows rows={pending}/></Disclosure>}
  </div>;
}

// Las sesiones largas cargan las filas de cada etapa sólo al abrir su detalle.
function Disclosure({title, children, initiallyOpen = false}) {
  const [expanded, setExpanded] = useState(initiallyOpen);
  return <details open={expanded} onToggle={e => setExpanded(e.currentTarget.open)}>
    <summary>{title}</summary>{expanded && children}
  </details>;
}

const RunDetail = React.memo(function RunDetail({run}) {
  const events = run.events ?? [];
  const stages = agruparEventos(events,run.service);
  return <div className="result"><RunHeading run={run}/>
    <p className="result-detail">{run.detail}</p>
    <SmsProgress run={run}/>
    {run.service === "celdas" && <CellReadings run={run}/>}
    <section className="event-section"><h3>Eventos del ensayo</h3>
      {events.length === 0 ? <p className="hint">La bitácora no contiene eventos.</p> : <>
        <p className="hint">{services[run.service] ?? run.service} · Abre una etapa para ver los comandos y sus respuestas en orden.</p>
        <div className="event-stages">{stages.map((stage,i) => <Disclosure key={i} title={stage.titulo} initiallyOpen={i === 0}>
          {stage.titulo === observacion && run.service === "celdas"
            ? <ReadingEvents rows={stage.filas}/> : <EventRows rows={stage.filas}/>}
        </Disclosure>)}</div>
        <Disclosure title={"Registro original ("+events.length+" eventos)"}>
          <ol className="log">{events.map((ev,i) => <li key={i}><time dateTime={ev.time}>{clock(ev.time)}</time>
            <span><b>{ev.event}</b> {ev.detail}</span></li>)}</ol>
        </Disclosure>
      </>}
    </section>
    {run.log && <p className="log-path">Bitácora JSONL · {run.log}</p>}
  </div>;
});

function locationView() {
  const [path, query] = window.location.hash.slice(1).split("?");
  const match = /^\/historial(?:\/([a-f0-9-]{36}))?\/?$/i.exec(path);
  if (!match) return {history:false};
  const requested = Number(new URLSearchParams(query).get("page") || 1);
  return {history:true, id:match[1], page:Number.isSafeInteger(requested) && requested > 0 ? requested : 1};
}

function historyLink(page, id) {
  return "#/historial" + (id ? "/" + encodeURIComponent(id) : "") + (page > 1 ? "?page=" + page : "");
}

function HistoryPage({route, latestId}) {
  const [response, setResponse] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const {page, id} = route;
  const path = id ? "history/" + encodeURIComponent(id) : "history?page=" + page + "&size=10";
  const refresh = id ? null : latestId;
  useEffect(() => {
    let active = true;
    api(path).then(data => {
      if (active) setResponse({path,data});
    }).catch(e => {
      if (active) setResponse({path,error:e.message});
    });
    return () => { active = false; };
  }, [path,refresh,attempt]);

  let content;
  if (response?.path !== path) {
    content = <p className="empty" role="status">Cargando…</p>;
  } else if (response.error) {
    content = <><p className="error" role="alert">{response.error}</p>
      <button className="light" onClick={() => setAttempt(n => n + 1)}>Volver a cargar</button></>;
  } else if (id) {
    content = <RunDetail key={id} run={response.data}/>;
  } else {
    const {rows,total,size,page:currentPage} = response.data;
    const pages = Math.max(1,Math.ceil(total / size));
    content = <>
      {rows.length > 0 ? <div className="history-scroll">
        <table aria-label="Ensayos de la página actual"><thead><tr>
          <th scope="col">Inicio</th><th scope="col">Servicio</th><th scope="col">Resultado</th><th scope="col">Detalle</th>
        </tr></thead><tbody>{rows.map(row => <tr key={row.id}>
          <td><time dateTime={row.started}>{dateTime(row.started)}</time></td>
          <td>{services[row.service]}</td><td><span className={"badge "+row.status}>{trialStatus(row)}</span></td>
          <td><a className="nav-button compact" href={historyLink(currentPage,row.id)} aria-label={"Ver detalle de "+services[row.service]+" del "+dateTime(row.started)}>Ver detalle</a></td>
        </tr>)}</tbody></table></div>
        : <p className="empty">{total ? "Esta página está vacía." : "Aún no hay ensayos terminados."}</p>}
      <nav className="pagination" aria-label="Páginas del historial">
        <button className="nav-button" disabled={currentPage <= 1} onClick={() => { window.location.hash = historyLink(Math.min(currentPage - 1,pages)); }}>Anterior</button>
        <span>Página {currentPage} de {pages}</span>
        <button className="nav-button" disabled={currentPage >= pages} onClick={() => { window.location.hash = historyLink(currentPage + 1); }}>Siguiente</button>
      </nav>
    </>;
  }
  return <div className="archive"><section className="card">
    {id && <div className="archive-title"><h2>Detalle del ensayo</h2><a className="nav-button" href={historyLink(page)}>Volver al historial</a></div>}
    {content}
  </section></div>;
}

function App() {
  const [route,setRoute] = useState(locationView);
  const [opts, setOpts] = useState(null);
  const [baudRates, setBaudRates] = useState([]);
  const [state, setState] = useState({active:null,history:[],lastError:null});
  const [preview, setPreview] = useState(null);
  const [action, setAction] = useState("");
  const [error, setError] = useState("");
  const [fieldErrors, setFieldErrors] = useState({});
  const [attention, setAttention] = useState(null);
  const [preparationError, setPreparationError] = useState(false);
  const [online, setOnline] = useState(false);
  const [ports, setPorts] = useState([]);
  const [portsLoaded, setPortsLoaded] = useState(false);
  const [portInfo, setPortInfo] = useState("");
  const [phone, setPhone] = useState(() => separarNumeroSms());
  const [phoneAttempted, setPhoneAttempted] = useState(false);
  const [stoppingId, setStoppingId] = useState(null);
  const stopLock = useRef(null);
  const lock = useRef(false);
  const revision = useRef(0);
  const nextPoll = useRef(null);
  const pollNow = useRef(null);
  const optionsRef = useRef(null);
  const inventoryRef = useRef({ports: [], loaded: false});
  const portRequest = useRef(0);
  const formRef = useRef(null);
  const previewRef = useRef(null);
  const errorRef = useRef(null);
  const connectionErrorRef = useRef(null);
  const lastConnectionError = useRef(null);
  const receivedState = useRef(false);

  useEffect(() => {
    if (!preview || !previewRef.current) return;
    previewRef.current.focus({preventScroll: true});
    previewRef.current.scrollIntoView({block: "start", behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth"});
  }, [preview]);

  useEffect(() => {
    if (!attention) return;
    let target = attention.field === "general" ? errorRef.current
      : attention.field === "destino_sms" ? formRef.current?.querySelector('.sms-destination [aria-invalid="true"]')
        : formRef.current?.elements.namedItem(attention.field);
    if (!target && attention.field === "destino_sms") target = document.getElementById("sms-number");
    enfocarError(target);
  }, [attention]);

  useEffect(() => {
    const id = state.lastError?.id;
    if (id && lastConnectionError.current && id !== lastConnectionError.current) enfocarError(connectionErrorRef.current);
    lastConnectionError.current = id || "none";
  }, [state.lastError?.id]);

  const focusError = field => setAttention({field});
  const updateOptions = useCallback(options => { optionsRef.current = options; setOpts(options); }, []);
  const invalidate = useCallback(() => {
    revision.current++;
    setPreview(null); setError(""); setPreparationError(false);
  }, []);

  function showFailure(failure, preparation = false) {
    const candidates = {...failure.fields, ...(failure.field ? {[failure.field]: failure.message} : {})};
    const fields = Object.fromEntries(Object.entries(candidates).filter(([field, message]) =>
      typeof message === "string" && (field === "destino_sms" || formRef.current?.elements.namedItem(field))));
    setPreparationError(preparation);
    setFieldErrors(fields);
    if (Object.keys(fields).length) {
      setError("");
      focusError(fields.destino_sms ? "destino_sms" : Object.keys(fields)[0]);
    } else {
      setError(failure.message);
      focusError("general");
    }
  }

  useEffect(() => {
    const navigate = () => {
      setRoute(locationView());
      window.scrollTo({top: 0, left: 0, behavior: "instant"});
    };
    window.addEventListener("hashchange",navigate);
    return () => window.removeEventListener("hashchange",navigate);
  }, []);

  useEffect(() => {
    let mounted = true;
    let polling = false;
    async function refreshState() {
      if (!mounted || polling) return;
      clearTimeout(nextPoll.current);
      polling = true;
      try {
        const data = await api("state");
        if (mounted) {
          if (!receivedState.current) {
            lastConnectionError.current = data.lastError?.id || "none";
            receivedState.current = true;
          }
          setState(data); setOnline(true);
        }
      } catch { if (mounted) setOnline(false); }
      finally {
        polling = false;
        if (mounted) nextPoll.current = setTimeout(refreshState, 900);
      }
    }
    pollNow.current = refreshState;
    refreshState();
    return () => { mounted = false; clearTimeout(nextPoll.current); };
  }, []);

  const loadOptions = useCallback(async () => {
    setError("");
    try {
      const data = await api("defaults");
      setBaudRates(data.baudRates);
      const inventory = inventoryRef.current;
      updateOptions(seleccionarPuerto(normalizarOpciones(data.options), inventory.ports, inventory.loaded));
      setPhone(separarNumeroSms(data.options.destino_sms));
      setPhoneAttempted(false);
      setFieldErrors({});
    }
    catch (e) { setError(e.message); setAttention({field: "general"}); }
  }, [updateOptions]);
  useEffect(() => { loadOptions(); }, [loadOptions]);

  function change(key, value) {
    if (optionsRef.current?.[key] === value) return;
    invalidate();
    setFieldErrors(previous => key === "servicio" ? {} : {...previous, [key]: undefined});
    const changed = normalizarOpciones({...optionsRef.current,[key]:value});
    if (key === "autenticacion" && value === "ninguna") { changed.usuario_apn = ""; changed.clave_apn = ""; }
    if (key === "perfil_datos" && value !== "personalizado") {
      changed.autenticacion = "ninguna"; changed.usuario_apn = ""; changed.clave_apn = "";
    }
    updateOptions(changed);
  }

  function changePhone(campos) {
    invalidate();
    setFieldErrors(previous => ({...previous, destino_sms: undefined}));
    setPhone(campos);
    updateOptions({...optionsRef.current, destino_sms: componerNumeroSms(campos)});
  }

  const listPorts = useCallback(async () => {
    const request = ++portRequest.current;
    setError("");
    setPortInfo("Buscando puertos…");
    try {
      const data = puertosAtDisponibles((await api("ports")).ports);
      if (request !== portRequest.current) return;
      inventoryRef.current = {ports: data, loaded: true};
      setPorts(data);
      setPortsLoaded(true);
      const previous = optionsRef.current;
      const selected = seleccionarPuerto(previous, data, true);
      if (selected !== previous) {
        invalidate();
        setFieldErrors(errors => ({...errors, puerto: undefined}));
        updateOptions(selected);
      }
      setPortInfo(data.length ? `${data.length === 1 ? "Un candidato AT SIMCom seleccionado" : `${data.length} candidatos AT SIMCom. Selecciona el puerto de la placa`}. La identidad A7670 se comprueba al ejecutar.`
        : "No hay candidatos AT SIMCom en el inventario. Conecta la placa y vuelve a buscar.");
    } catch (e) {
      if (request === portRequest.current) { setPortInfo(""); setError(e.message); setAttention({field: "general"}); }
    }
  }, [invalidate, updateOptions]);
  useEffect(() => { listPorts(); }, [listPorts]);

  async function prepare(e) {
    e.preventDefault();
    if (lock.current) return;
    setPreparationError(false);
    const errors = {};
    for (const input of formRef.current.elements) {
      if (input.name && input.willValidate && !input.validity.valid) errors[input.name] = mensajeValidez(input);
    }
    if (opts.servicio === "sms" && opts.tipo_demo === "texto" && !String(opts.texto_demo ?? "").trim()) {
      errors.texto_demo = "Escribe el texto de la muestra.";
    }
    if (!portsLoaded) errors.puerto = "Espera a que termine la búsqueda de puertos.";
    else if (!opts.puerto || !ports.some(p => p.puerto === opts.puerto)) {
      errors.puerto = ports.length ? "Selecciona un puerto AT del inventario." : "No hay candidatos AT SIMCom. Conecta la placa y pulsa Buscar puertos.";
    }
    setFieldErrors(errors);
    if (opts.servicio === "sms") {
      setPhoneAttempted(true);
      if (!validarNumeroSms(phone).valido) {
        setPreview(null);
        setPreparationError(true);
        setError("");
        focusError("destino_sms");
        return;
      }
    }
    if (Object.keys(errors).length) {
      setPreview(null);
      setPreparationError(true);
      setError("");
      focusError(Object.keys(errors)[0]);
      return;
    }
    lock.current = true; setAction("preview"); setError(""); setPreview(null);
    const current = ++revision.current;
    try {
      const options = opts.servicio === "celdas"
        ? {servicio: "celdas", red: "actual", puerto: opts.puerto, baudios: opts.baudios}
        : {...opts, destino_sms: opts.servicio === "sms" ? validarNumeroSms(phone).e164 : ""};
      const result = await api("preview",{options});
      if (current === revision.current) setPreview(result);
    } catch (e) { if (current === revision.current) showFailure(e, true); }
    finally { lock.current = false; setAction(""); }
  }

  async function run() {
    if (lock.current || !preview?.token || state.active) return;
    setPreparationError(false);
    lock.current = true; setAction("run"); setError("");
    const token = preview.token;
    setPreview(null);
    try {
      await api("run",{token});
    } catch (e) {
      showFailure(new Error(e.message + " Revisa el monitor antes de iniciar otro ensayo."));
    } finally {
      await pollNow.current?.();
      lock.current = false; setAction("");
    }
  }

  async function stopObservation() {
    const run = state.active;
    if (run?.service !== "celdas" || run.stopRequested || stopLock.current === run.id) return;
    stopLock.current = run.id;
    setStoppingId(run.id);
    setError("");
    try {
      await api("stop", {id: run.id});
    } catch (e) {
      if (stopLock.current === run.id) {
        stopLock.current = null;
        setStoppingId(null);
        if (e.status !== 409) showFailure(e);
      }
    } finally {
      await pollNow.current?.();
    }
  }

  const current = state.active || state.history[0];
  const activeCells = state.active?.service === "celdas";
  const stopping = activeCells && (state.active.stopRequested || state.active.id === stoppingId);
  let activity = "En espera de orden";
  if (state.active) activity = statuses[state.active.status] || "Ensayo en curso";
  if (activeCells && state.active.status === "running") activity = "Observación en curso";
  if (stopping) activity = "Deteniendo observación";
  if (!online) activity = "Estado desconocido";
  return <>
    <header><div className="bar"><a className="brand" href="#/pruebas" aria-label="OHM Formula Racing, ir a configuración"
      onClick={() => window.scrollTo({top: 0, left: 0, behavior: "instant"})}><img src={logo} alt=""/><strong>OHM</strong><span>Formula Racing</span></a>
      <div className={"connection "+(online?"up":"")}><span/>{online ? "Panel conectado" : "Sin conexión"}</div></div></header>
    <main><section className="hero"><div className="page-title"><div><p className="model">SIMCom / BK-A7670SA-MASA</p><h1>{route.history ? "Historial de ensayos" : "Banco de ensayos celulares"}</h1></div>
      <div className="session-state"><div className="activity"><span className={state.active?"pulse":""}/>{activity}</div>
        {route.history && <a className="nav-button" href="#/pruebas">{state.active ? "Ver ensayo activo" : "Volver a Pruebas"}</a>}
        {!route.history && state.hasSuccessfulTrials === true && <a className="nav-button" href="#/historial">Ver historial de ensayos</a>}
      </div></div></section>
    {route.history ? (state.hasSuccessfulTrials === true
      ? <HistoryPage route={route} latestId={state.history[0]?.id}/>
      : <div className="archive"><p className="card" role="status">{state.hasSuccessfulTrials === false
          ? "El historial estará disponible tras el primer ensayo correcto." : "Esperando el estado del panel…"}</p></div>) :
    <div className="layout"><section className="card setup"><h2>Configurar ensayo</h2>
      {error && <p ref={errorRef} className="error" role="alert" tabIndex="-1">{error}</p>}
      {opts ? <form ref={formRef} noValidate onSubmit={prepare}>
        <fieldset disabled={!!action || !!state.active}><div className="service-choice">
          <Choice name="servicio" title="Servicio" value={opts.servicio} items={services} error={fieldErrors.servicio} onChange={v => change("servicio",v)}/>
        </div>
        <Fields opts={opts} change={change} ports={ports} portsLoaded={portsLoaded} refresh={listPorts} portInfo={portInfo} baudRates={baudRates}
          phone={phone} changePhone={changePhone} phoneAttempted={phoneAttempted} errors={fieldErrors}/>
        <button className="primary" disabled={!online} type="submit">{action === "preview" ? "Validando…" : "Preparar vista previa"}</button>
        </fieldset></form> : <button className="light" onClick={loadOptions}>Cargar configuración</button>}
    </section><aside>
      <section ref={previewRef} className="card preview" tabIndex="-1" aria-labelledby="preview-title"><h2 id="preview-title">Vista previa</h2>
        {preview ? <><div className="run-title"><strong>{services[opts.servicio]}</strong></div>
          {opts.servicio === "sms" && opts.cantidad_sms > 1 && <p className="hint">2 s entre envíos. La tanda se detiene ante un fallo.</p>}
          <pre>{preview.preview}</pre>
          {preview.reason && <p className="error">{preview.reason}</p>}
          <button type="button" disabled={!preview.executable || !!action || !!state.active || !online} className="execute" onClick={run}>
            {opts.servicio === "celdas" ? "Iniciar observación" : opts.servicio === "sms"
              ? `Enviar ${opts.cantidad_sms ?? 1} SMS` : "Ejecutar una vez en la placa"}</button></> :
          <p className="empty">Prepara la vista previa para revisar la operación y habilitar su ejecución.</p>}
      </section>
      <section className="card session-summary"><h2>{state.active ? "Ensayo activo" : current ? "Último ensayo" : "Estado del ensayo"}</h2>
        {!state.active && current && preparationError && <p className="hint previous-trial">Este resultado corresponde al ensayo anterior. El formulario actual aún no inició otro ensayo.</p>}
        {activeCells && <div className="stop-control">
          <button type="button" className="stop" disabled={stopping || !online} onClick={stopObservation}>Detener observación</button>
          {stopping && <p className="hint" role="status">Deteniendo: termina la lectura pendiente.</p>}
        </div>}
        {state.lastError && <div ref={connectionErrorRef} key={state.lastError.id} className="connection-error" role="alert" tabIndex="-1">
          <div><strong>Error de conexión con la placa</strong><time>{clock(state.lastError.time)}</time></div>
          <p>{state.lastError.detail}</p></div>}
        {(current || !state.lastError) && <RunSummary run={current} historyAvailable={state.hasSuccessfulTrials === true}/>}
      </section>
    </aside></div>}</main></>;
}

createRoot(document.getElementById("root")).render(<App/>);

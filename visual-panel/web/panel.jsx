import React, {useCallback, useEffect, useRef, useState} from "react";
import {createRoot} from "react-dom/client";
import logo from "./ohm.png";
import "./panel.css";

const services = {sms: "SMS", ping: "Ping ICMP", http: "HTTP GET", celdas: "Observación de celdas"};
const networks = {actual: "Actual", auto: "Automática", gsm: "GSM · 2G", lte: "LTE · 4G"};
const cellColumns = {role: "Función", operator: "Operador", technology: "Tecnología", plmn: "PLMN", tac: "TAC", tai: "TAI", eci: "ECI", pci: "PCI", earfcn: "EARFCN", rsrp: "RSRP", rsrq: "RSRQ"};
const statuses = {connecting: "Comprobando placa", running: "En ejecución", passed: "Correcto", failed: "Fallido", uncertain: "Incierto"};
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
    throw error;
  }
  return data;
}

function Field({title, ...props}) {
  return <label className="field"><span>{title}</span><input {...props}/></label>;
}

function Choice({title, items, value, onChange}) {
  return <label className="field"><span>{title}</span>
    <select value={value} onChange={e => onChange(e.target.value)}>
      {Object.entries(items).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select></label>;
}

function Fields({opts, change, ports, refresh, portInfo, baudRates}) {
  const cells = opts.servicio === "celdas";
  const select = (key, title, items) => <Choice title={title} items={items} value={opts[key]} onChange={val => change(key,val)}/>;
  const input = (key, title, props={}) => <Field title={title} value={opts[key] ?? ""} autoComplete="off" {...props}
    onChange={e => change(key, e.target.type === "number" && e.target.value !== "" ? e.target.valueAsNumber : e.target.value)}/>;
  const num = (key, title, min, max, step=1) => input(key,title,{type:"number",min,max,step,required:true});
  return <>
    <div className="group"><h3>Conexión</h3>
      <div className="fields">
        {cells ? <p className="hint wide">Tecnología y operador se detectan durante la observación.</p> : select("red","Preferencia de red",networks)}
        <label className="field"><span>Velocidad del puerto (baud)</span>
          <select value={opts.baudios} aria-describedby="baud-help" onChange={e => change("baudios", Number(e.target.value))}>
            {baudRates.map(rate => <option key={rate} value={rate}>{rate}</option>)}
          </select></label>
        <p className="hint wide" id="baud-help">USB: 115200 recomendado. Esta selección abre el puerto del PC; no cambia la UART del módem. Para ESP32, ambos extremos deben coincidir.</p>
        <div className="wide port-line"><label className="field"><span>Puerto AT</span>
          <select value={opts.puerto ?? ""} onChange={e => change("puerto", e.target.value || null)}>
            <option value="">Detectar un único puerto AT</option>
            {opts.puerto && !ports.some(p => p.puerto === opts.puerto) && <option>{opts.puerto}</option>}
            {ports.map(p => <option key={p.puerto} value={p.puerto} disabled={!p.candidato_at}>{p.puerto} · {p.descripcion}</option>)}
          </select></label><button className="light" type="button" onClick={refresh}>Buscar puertos</button>
        </div>
        {portInfo && <p className="hint wide" role="status">{portInfo}</p>}
      </div>
    </div>
    {opts.servicio === "sms" && <div className="group"><h3>Mensaje de prueba</h3>
      <div className="fields">
        {input("destino_sms","Número autorizado",{type:"tel",placeholder:"+ · Código de país y número"})}
        {select("tipo_demo","Tipo de muestra",{telemetria:"Telemetría",contador:"Contador",texto:"Texto"})}
        {num("secuencia","Secuencia",1)}
        {opts.tipo_demo === "texto" && input("texto_demo","Texto de la muestra",{required:true})}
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
      {num("espera_registro","Registro celular (s)",1,300)}
      {opts.servicio === "sms" && <>{num("espera_prompt_sms","Prompt de escritura (s)",1,60)}{num("espera_envio_sms","Confirmación SMS (s)",1,120)}</>}
      {opts.servicio === "ping" && num("tiempo_ping_ms","Respuesta del eco (ms)",10000,100000)}
      {opts.servicio === "http" && <>{num("conexion_http","Conexión HTTP (s)",20,120)}{num("recepcion_http","Recepción HTTP (s)",2,120)}</>}
    </div></details>}
  </>;
}

function CellTable({cells}) {
  const columns = cells.some(cell => "lac" in cell || "cellId" in cell)
    ? {...cellColumns, lac: "LAC", cellId: "Cell ID"} : cellColumns;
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
  const [selectedTime, setSelectedTime] = useState("");
  const observations = (run.observations ?? []).slice().sort((a,b) => Date.parse(b.time) - Date.parse(a.time));
  const selected = observations.find(reading => reading.time === selectedTime);
  const latestTime = run.observedAt ?? observations[0]?.time;
  const latestCells = run.cells ?? observations[0]?.cells ?? [];
  const cells = selected?.cells ?? latestCells;
  const observedAt = selected?.time ?? latestTime;
  const count = run.observationCount ?? (observations.length || (latestCells.length ? 1 : 0));
  return <div className="cell-readings">
    <p className="reading-count">Lecturas registradas <strong>{count}</strong></p>
    {observations.length > 0 && <label className="field"><span>Lectura mostrada</span>
      <select value={selected?.time ?? ""} onChange={e => setSelectedTime(e.target.value)}>
        <option value="">Última lectura</option>
        {observations.map(reading => <option key={reading.time} value={reading.time}>{dateTime(reading.time)}</option>)}
      </select></label>}
    {observedAt && <p className="reading-time"><time dateTime={observedAt}>{dateTime(observedAt)}</time></p>}
    {selected?.detail && <p className="hint">{selected.detail}</p>}
    {cells.length > 0 ? <CellTable cells={cells}/> : observedAt && <p className="hint">La lectura seleccionada no contiene celdas.</p>}
  </div>;
}

function Result({run}) {
  if (!run) return <p className="empty">El resultado y los eventos aparecerán al ejecutar el primer ensayo.</p>;
  if (run.status === "connecting") return <p role="status" className="result-detail">Comprobando el puerto AT y la identidad de la placa…</p>;
  return <div className="result">
    <div className="run-title"><strong>{services[run.service]}</strong><span className={"badge "+run.status}>{run.service === "celdas" && run.status === "running" ? "Observación en curso" : statuses[run.status]}</span></div>
    <p className="run-meta">{run.service === "celdas" ? "Inicio" : networks[run.red]} · {dateTime(run.started)}</p>
    <p role="status" className="result-detail">{run.detail}</p>
    {run.service === "celdas" && <CellReadings key={run.id} run={run}/>}
    {run.log && <p className="log-path">Bitácora JSONL · {run.log}</p>}
    <details open key={run.id}><summary>Eventos del ensayo ({run.events.length})</summary>
      <ol className="log">{run.events.map((ev,i) => <li key={i}><time>{clock(ev.time)}</time>
        <span><b>{ev.event}</b> {ev.detail}</span></li>)}</ol></details>
  </div>;
}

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

  const title = id ? "Detalle del ensayo" : "Ensayos finalizados";
  let content;
  if (response?.path !== path) {
    content = <p className="empty" role="status">Cargando…</p>;
  } else if (response.error) {
    content = <><p className="error" role="alert">{response.error}</p>
      <button className="light" onClick={() => setAttempt(n => n + 1)}>Volver a cargar</button></>;
  } else if (id) {
    content = <Result run={response.data}/>;
  } else {
    const {rows,total,size,page:currentPage} = response.data;
    const pages = Math.max(1,Math.ceil(total / size));
    content = <>
      <p className="history-total">{total} {total === 1 ? "ensayo registrado" : "ensayos registrados"}</p>
      {rows.length > 0 ? <div className="history-scroll">
        <table aria-label="Ensayos de la página actual"><thead><tr>
          <th scope="col">Inicio</th><th scope="col">Servicio</th><th scope="col">Resultado</th><th scope="col">Detalle</th>
        </tr></thead><tbody>{rows.map(row => <tr key={row.id}>
          <td><time dateTime={row.started}>{dateTime(row.started)}</time></td>
          <td>{services[row.service]}</td><td><span className={"badge "+row.status}>{statuses[row.status]}</span></td>
          <td><a href={historyLink(currentPage,row.id)} aria-label={"Ver detalle de "+services[row.service]+" del "+dateTime(row.started)}>Ver detalle</a></td>
        </tr>)}</tbody></table></div>
        : <p className="empty">{total ? "Esta página está vacía." : "Aún no hay ensayos terminados."}</p>}
      <nav className="pagination" aria-label="Páginas del historial">
        <button className="light" disabled={currentPage <= 1} onClick={() => { window.location.hash = historyLink(Math.min(currentPage - 1,pages)); }}>Anterior</button>
        <span>Página {currentPage} de {pages}</span>
        <button className="light" disabled={currentPage >= pages} onClick={() => { window.location.hash = historyLink(currentPage + 1); }}>Siguiente</button>
      </nav>
    </>;
  }
  return <div className="archive"><section className="card">
    <div className="archive-title"><h2>{title}</h2>{id && <a href={historyLink(page)}>Volver al historial</a>}</div>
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
  const [online, setOnline] = useState(false);
  const [ports, setPorts] = useState([]);
  const [portInfo, setPortInfo] = useState("");
  const [stoppingId, setStoppingId] = useState(null);
  const stopLock = useRef(null);
  const lock = useRef(false);
  const revision = useRef(0);
  const nextPoll = useRef(null);
  const pollNow = useRef(null);

  useEffect(() => {
    const navigate = () => setRoute(locationView());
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
        if (mounted) { setState(data); setOnline(true); }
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
      setOpts(data.options);
    }
    catch (e) { setError(e.message); }
  }, []);
  useEffect(() => { loadOptions(); }, [loadOptions]);

  function invalidate() { revision.current++; setPreview(null); setError(""); }
  function change(key, value) {
    invalidate();
    setOpts(prev => {
      const changed = {...prev,[key]:value};
      if (key === "autenticacion" && value === "ninguna") { changed.usuario_apn = ""; changed.clave_apn = ""; }
      if (key === "perfil_datos" && value !== "personalizado") {
        changed.autenticacion = "ninguna"; changed.usuario_apn = ""; changed.clave_apn = "";
      }
      return changed;
    });
  }

  async function listPorts() {
    setPortInfo("Buscando puertos…");
    try {
      const data = (await api("ports")).ports;
      setPorts(data);
      setPortInfo(data.some(p => p.candidato_at) ? "Inventario actualizado." : "Sin puertos AT SIMCom identificados.");
    } catch (e) { setPortInfo(e.message); }
  }

  async function prepare(e) {
    e.preventDefault();
    if (lock.current) return;
    lock.current = true; setAction("preview"); setError(""); setPreview(null);
    const current = ++revision.current;
    try {
      const options = opts.servicio === "celdas"
        ? {servicio: "celdas", red: "actual", puerto: opts.puerto, baudios: opts.baudios} : opts;
      const result = await api("preview",{options});
      if (current === revision.current) setPreview(result);
    } catch (e) { if (current === revision.current) setError(e.message); }
    finally { lock.current = false; setAction(""); }
  }

  async function run() {
    if (lock.current || !preview?.token || state.active) return;
    lock.current = true; setAction("run"); setError("");
    const token = preview.token;
    setPreview(null);
    try {
      await api("run",{token});
    } catch (e) {
      setError(e.message + " Revisa el monitor antes de iniciar otro ensayo.");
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
        if (e.status !== 409) setError(e.message);
      }
    } finally {
      await pollNow.current?.();
    }
  }

  const current = state.active || state.history[0];
  const activeCells = state.active?.service === "celdas";
  const stopping = activeCells && (state.active.stopRequested || state.active.id === stoppingId);
  const showCellMonitor = (current?.service ?? opts?.servicio) === "celdas";
  let activity = "En espera de orden";
  if (state.active) activity = statuses[state.active.status] || "Ensayo en curso";
  if (activeCells && state.active.status === "running") activity = "Observación en curso";
  if (stopping) activity = "Deteniendo observación";
  if (!online) activity = "Estado desconocido";
  return <>
    <header><div className="bar"><div className="brand"><img src={logo} alt=""/><strong>OHM</strong><span>Formula Racing</span></div>
      <div className={"connection "+(online?"up":"")}><span/>{online ? "Panel conectado" : "Sin conexión"}</div></div></header>
    <main><section className="hero"><div className="page-title"><div><p className="model">SIMCom / BK-A7670SA-MASA</p><h1>{route.history ? "Historial de ensayos" : "Banco de ensayos celulares"}</h1></div>
      <div className="session-state"><div className="activity"><span className={state.active?"pulse":""}/>{activity}</div>
        {route.history && <a className="hero-link" href="#/pruebas">{state.active ? "Ver ensayo activo" : "Volver a Pruebas"}</a>}
        {!route.history && state.hasSuccessfulTrials === true && <a className="hero-link" href="#/historial">Ver historial de ensayos</a>}
      </div></div></section>
    {route.history ? (state.hasSuccessfulTrials === true
      ? <HistoryPage route={route} latestId={state.history[0]?.id}/>
      : <div className="archive"><p className="card" role="status">{state.hasSuccessfulTrials === false
          ? "El historial estará disponible tras el primer ensayo correcto." : "Esperando el estado del panel…"}</p></div>) :
    <div className="layout"><section className="card setup"><h2>Configurar ensayo</h2>
      {error && <p className="error" role="alert">{error}</p>}
      {opts ? <form onSubmit={prepare}>
        <fieldset disabled={!!action || !!state.active}><div className="service-choice">
          <Choice title="Servicio" value={opts.servicio} items={services} onChange={v => change("servicio",v)}/>
        </div>
        <Fields opts={opts} change={change} ports={ports} refresh={listPorts} portInfo={portInfo} baudRates={baudRates}/>
        <button className="primary" disabled={!online} type="submit">{action === "preview" ? "Validando…" : "Preparar vista previa"}</button>
        </fieldset></form> : <button className="light" onClick={loadOptions}>Cargar configuración</button>}
    </section><aside>
      <section className="card preview"><h2>Vista previa</h2>
        {preview ? <><div className="run-title"><strong>{services[opts.servicio]}</strong></div>
          <pre>{preview.preview}</pre>
          {preview.reason && <p className="error">{preview.reason}</p>}
          <button type="button" disabled={!preview.executable || !!action || !!state.active || !online} className="execute" onClick={run}>
            {opts.servicio === "celdas" ? "Iniciar observación" : "Ejecutar una vez en la placa"}</button></> :
          <p className="empty">Prepara la vista previa para revisar la operación y habilitar su ejecución.</p>}
      </section>
      <section className={showCellMonitor ? "card cell-session" : "card"}><h2>{showCellMonitor ? "Monitor de celdas" : "Monitor del ensayo"}</h2>
        {activeCells && <div className="stop-control">
          <button type="button" className="stop" disabled={stopping || !online} onClick={stopObservation}>Detener observación</button>
          {stopping && <p className="hint" role="status">Deteniendo: termina la lectura pendiente.</p>}
        </div>}
        {state.lastError && <div key={state.lastError.id} className="connection-error" role="alert">
          <div><strong>Error de conexión con la placa</strong><time>{clock(state.lastError.time)}</time></div>
          <p>{state.lastError.detail}</p></div>}
        {(current || !state.lastError) && <Result run={current}/>}
      </section>
    </aside></div>}</main></>;
}

createRoot(document.getElementById("root")).render(<App/>);

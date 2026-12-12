import React, {useEffect, useRef, useState} from "react";
import {paisesSms, limitesSms, sinSeparadores, prepararPegadoSms, erroresEdicionSms, validarNumeroSms} from "./numero_sms.mjs";
import areas from "./areas_sms.json";

function Bandera({pais}) {
  return <svg className="country-flag" viewBox="0 0 30 20" aria-hidden="true" focusable="false">
    {pais === "PE" && <><rect width="30" height="20" fill="#d91023"/><rect x="10" width="10" height="20" fill="white"/></>}
    {pais === "BR" && <><rect width="30" height="20" fill="#009739"/><path d="M15 2 28 10 15 18 2 10Z" fill="#ffdf00"/>
      <circle cx="15" cy="10" r="5" fill="#002776"/><path d="M10.2 8.8Q15.5 7.8 19.6 12" stroke="white" strokeWidth=".8" fill="none"/></>}
    {pais === "US" && <><rect width="30" height="20" fill="white"/>
      {Array.from({length:7},(_,i)=><rect key={i} y={i*40/13} width="30" height={20/13} fill="#b22234"/>)}
      <rect width="12" height={140/13} fill="#3c3b6e"/>
      {Array.from({length:9},(_,row)=>Array.from({length:row%2 ? 5:6},(_,col)=><path key={`${row}-${col}`}
        d="M0-.5 .12-.16 .48-.16 .19.06 .3.42 0 .21-.3.42-.19.06-.48-.16-.12-.16Z"
        transform={`translate(${1+col*2+(row%2)},${.65+row*1.18})`} fill="white"/>))}</>}
  </svg>;
}

function PaisSelector({value, onChange, error}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const root = useRef(null), button = useRef(null);
  const entries = Object.entries(paisesSms);
  useEffect(() => {
    if (!open) return;
    const close = event => { if (!root.current?.contains(event.target)) setOpen(false); };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, [open]);
  function choose(index) { onChange(entries[index][0]); setOpen(false); button.current?.focus(); }
  function keyDown(event) {
    const key = event.key;
    if (key === "Escape") { setOpen(false); event.preventDefault(); }
    else if (["ArrowDown","ArrowUp","Home","End"].includes(key)) {
      event.preventDefault();
      setActive(key === "Home" ? 0 : key === "End" ? entries.length-1 : !open
        ? Math.max(0,entries.findIndex(([code])=>code===value))
        : (active + (key === "ArrowDown" ? 1:-1) + entries.length)%entries.length);
      setOpen(true);
    } else if (open && (key === "Enter" || key === " ")) { event.preventDefault(); choose(active); }
  }
  return <div className="field country-picker" ref={root}
    onBlur={e=>{if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);}}>
    <span id="sms-country-label">País</span>
    <button ref={button} id="sms-country" type="button" role="combobox" aria-expanded={open} aria-controls="sms-countries"
      aria-haspopup="listbox" aria-labelledby="sms-country-label sms-country-value" aria-invalid={!!error}
      aria-describedby={error ? "sms-country-error" : undefined}
      aria-activedescendant={open ? `sms-country-${entries[active][0]}` : undefined}
      className="country-trigger" onKeyDown={keyDown} onClick={()=>{setActive(Math.max(0,entries.findIndex(([code])=>code===value)));setOpen(!open);}}>
      {paisesSms[value] && <Bandera pais={value}/>}<span id="sms-country-value">{paisesSms[value] ?? "Selecciona país"}</span>
      <span className="country-chevron" aria-hidden="true">⌄</span>
    </button>
    {open && <ul className="country-options" role="listbox" id="sms-countries" aria-label="País">
      {entries.map(([code,label],i)=><li key={code} role="option" id={`sms-country-${code}`} aria-selected={value===code}
        className={active===i ? "highlighted":""} onPointerMove={()=>setActive(i)} onPointerDown={e=>e.preventDefault()} onClick={()=>choose(i)}>
        <Bandera pais={code}/><span>{label}</span>
      </li>)}
    </ul>}
    {error && <small id="sms-country-error" className="field-error" role="alert">{error}</small>}
  </div>;
}

export default function SmsDestination({campos, change, attempted, serverError}) {
  const [touched, setTouched] = useState({});
  const [pasteError, setPasteError] = useState("");
  const [areaOpen, setAreaOpen] = useState(false);
  const [activeArea, setActiveArea] = useState(0);
  const numberInput = useRef(null);
  const areaList = useRef(null);
  const limits = limitesSms[campos.pais] ?? limitesSms.PE;
  const hasArea = limits.area > 0;
  const full = validarNumeroSms(campos), partial = erroresEdicionSms(campos);
  const fieldError = key => (pasteError.field === key && pasteError.message) || partial[key]
    || ((attempted || (touched[key] && campos[key])) && full.errores[key]) || (key === "numero" && serverError) || "";
  const catalog = areas[campos.pais] ?? [];
  const matches = (campos.area?.length ?? 0) >= 2 ? catalog.filter(a=>a.codigo.startsWith(campos.area)) : [];
  const region = catalog.find(a=>a.codigo===campos.area)?.region;
  const suggestionsOpen = areaOpen && matches.length > 0;
  useEffect(() => {
    const list = areaList.current, item = list?.children[activeArea];
    if (!suggestionsOpen || !item) return;
    const top = item.offsetTop, bottom = top + item.offsetHeight;
    if (top < list.scrollTop) list.scrollTop = top;
    else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight + 4;
  }, [activeArea, suggestionsOpen, campos.area, campos.pais]);
  function update(next) { setPasteError(""); change(next); }
  function edit(part, value) {
    const cleaned = sinSeparadores(value);
    if (cleaned.length > limits[part]) { setPasteError({field:part, message:`Máximo ${limits[part]} dígitos en ${part === "area" ? "el área":"el número"}.`}); return; }
    update({...campos,[part]:cleaned});
    if (part === "area") { setAreaOpen(true); setActiveArea(0); }
  }
  function paste(event, part) {
    event.preventDefault();
    const result = prepararPegadoSms(campos, part, event.clipboardData.getData("text"));
    if (result.error) { setPasteError({field:part, message:result.error}); return; }
    update(result.campos); setAreaOpen(false); setTouched({});
  }
  function selectArea(index) {
    update({...campos,area:matches[index].codigo}); setAreaOpen(false); numberInput.current?.focus();
  }
  function areaKeyDown(event) {
    if (event.key === "Escape") { setAreaOpen(false); event.preventDefault(); }
    else if (matches.length && ["ArrowDown","ArrowUp"].includes(event.key)) {
      event.preventDefault(); setAreaOpen(true);
      setActiveArea(i=>!areaOpen ? 0 : (i+(event.key === "ArrowDown" ? 1:-1)+matches.length)%matches.length);
    } else if (suggestionsOpen && event.key === "Enter") { event.preventDefault(); selectArea(Math.min(activeArea,matches.length-1)); }
  }
  return <div className="sms-destination wide">
    <div className={"phone-fields"+(hasArea ? " with-area":"")}>
      <PaisSelector value={campos.pais} error={fieldError("pais")} onChange={pais=>{
        update({pais,area:"",numero:""}); setTouched({}); setAreaOpen(false);
      }}/>
      {hasArea && <div className="field area-picker">
        <label htmlFor="sms-area">{campos.pais === "BR" ? "DDD":"Área"}</label>
        <input id="sms-area" type="tel" inputMode="numeric" autoComplete="off" maxLength={limits.area}
          value={campos.area ?? ""} placeholder={campos.pais === "BR" ? "Ej. 11":"Ej. 202"}
          role="combobox" aria-autocomplete="list" aria-expanded={suggestionsOpen} aria-controls="sms-area-options"
          aria-activedescendant={suggestionsOpen ? `sms-area-${matches[Math.min(activeArea,matches.length-1)].codigo}`:undefined}
          aria-invalid={!!fieldError("area")} aria-describedby={fieldError("area") ? "sms-area-error":undefined}
          onChange={e=>edit("area",e.target.value)} onPaste={e=>paste(e,"area")} onKeyDown={areaKeyDown}
          onFocus={()=>setAreaOpen(true)} onBlur={()=>{setTouched(t=>({...t,area:true}));setAreaOpen(false);}}/>
        {suggestionsOpen && <ul ref={areaList} className="area-options" id="sms-area-options" role="listbox" aria-label="Códigos y regiones">
          {matches.map((area,i)=><li key={area.codigo} role="option" id={`sms-area-${area.codigo}`}
            aria-selected={campos.area===area.codigo} className={activeArea===i ? "highlighted":""}
            onPointerMove={()=>setActiveArea(i)} onPointerDown={e=>e.preventDefault()} onClick={()=>selectArea(i)}>
            <strong>{area.codigo}</strong><span title={area.region}>{area.region}</span>
          </li>)}
        </ul>}
        {fieldError("area") && <small id="sms-area-error" className="field-error" role="alert">{fieldError("area")}</small>}
      </div>}
      <label className="field"><span>{campos.pais === "US" ? "Número local":"Celular"}</span>
        <input ref={numberInput} id="sms-number" type="tel" inputMode="numeric" autoComplete="off"
          maxLength={limits.numero} value={campos.numero} placeholder={campos.pais === "US" ? "Ej. 5550123":"Ej. 987654321"}
          aria-invalid={!!fieldError("numero")} aria-describedby={fieldError("numero") ? "sms-number-error":undefined}
          onChange={e=>edit("numero",e.target.value)} onPaste={e=>paste(e,"numero")}
          onBlur={()=>setTouched(t=>({...t,numero:true}))}/>
        {fieldError("numero") && <small id="sms-number-error" className="field-error" role="alert">{fieldError("numero")}</small>}
      </label>
    </div>
    {(full.valido || region) && <p className="phone-result">
      {full.valido && <strong>{full.e164}</strong>}{full.valido && region ? " — ":""}{region}
    </p>}
  </div>;
}

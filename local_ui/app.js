"use strict";
const $=id=>document.getElementById(id);
// Keep the launch capability out of copied URLs and persistent localStorage.
// A reload loses JS globals, but keeps this tab's origin-specific sessionStorage.
const phone=document.documentElement.hasAttribute("data-phone");
const sessionKey="aida.launch";
let token=location.hash.slice(1);
let tabStorage=true;
if(phone){
  token="paired-iphone"; // CSRF marker only. Tailscale authenticates the phone.
  document.title="Aida";
  document.querySelector("header small").textContent="Private · Tailscale";
  $("continuing").textContent="Your conversation is still active. Earlier messages aren’t shown here.";
  document.querySelector("#chat > .hint:last-child").textContent="End session quits Aida on your Mac and lets it sleep.";
}else try{
  if(token)sessionStorage.setItem(sessionKey,token);
  else token=sessionStorage.getItem(sessionKey)||"";
}catch{tabStorage=false}
if(location.hash)history.replaceState(null,"","/");
// Each launch uses a fresh port. Comet can paint a globe before it caches
// the favicon. Refresh the clean address once without reloading the chat.
window.addEventListener("load",()=>setTimeout(()=>{
  if(location.pathname==="/"&&!location.search&&!location.hash)
    history.replaceState(history.state,"","/");
},1000),{once:true});
let connected=false, documentLimit=0, documentReview=false;
let phoneStopped=false;
let state, pending=false, previewed;
let speaking=false,clip=null,player=null,audioURL=null,voiceEpoch=0,engine="",muteQueued=false;
function voiceStatus(msg){
  $("voiceStatus").textContent=msg;
  $("voiceStatus").hidden=!msg;
}
function stopAudio(discard=false){
  voiceEpoch++;
  if(player){player.pause();player.currentTime=0}
  if(discard){
    if(audioURL)URL.revokeObjectURL(audioURL);
    player=null;clip=null;audioURL=null;engine="";
  }
  $("playback").hidden=!clip;
  $("playback").textContent="Replay";
  voiceStatus(speaking?"Voice on · Eligible replies only":"");
}
async function playClip(){
  if(!clip||!speaking)return;
  const epoch=++voiceEpoch;
  $("playback").hidden=false;
  $("playback").textContent="Stop";
  try{
    if(!player){
      voiceStatus("Preparing local voice…");
      const data=await api("audio",{clip});
      if(epoch!==voiceEpoch)return;
      engine=data.engine;
      const bytes=Uint8Array.from(atob(data.wav),c=>c.charCodeAt(0));
      audioURL=URL.createObjectURL(new Blob([bytes],{type:"audio/wav"}));
      player=new Audio(audioURL);
    }
    player.onended=()=>{
      if(epoch!==voiceEpoch)return;
      $("playback").textContent="Replay";
      voiceStatus(engine+" · Finished");
    };
    await player.play();
    if(epoch===voiceEpoch)voiceStatus(engine+" · Speaking");
  }catch(e){
    if(epoch!==voiceEpoch)return;
    $("playback").textContent="Replay";
    voiceStatus(e.name==="NotAllowedError"?"Press Replay to allow audio.":e.message);
  }
}
function showVoice(result){
  if(muteQueued)return;
  speaking=result.enabled;stopAudio(true);
  $("voice").setAttribute("aria-pressed",String(speaking));
  $("voiceTitle").textContent=speaking?"Voice on":"Voice off";
  $("voiceMode").hidden=!speaking;
  $("voiceMode").value=result.mode;
  clip=result.clip;
  if(clip)playClip();
  else if(speaking)voiceStatus(result.note?result.note.replace(/^\[voice: |\]$/g,""):"Voice on · Eligible replies only");
}
$("playback").onclick=()=>$("playback").textContent==="Stop"?stopAudio():playClip();
function setVoice(command){
  stopAudio(true);
  if(pending&&command==="off"){
    muteQueued=true;
    $("voiceTitle").textContent="Muting…";
    return;
  }
  task(async()=>showVoice(await api("voice",{command})));
}
$("voice").onclick=()=>setVoice(speaking?"off":"on");
$("voiceMode").onchange=()=>setVoice($("voiceMode").value);
window.addEventListener("pagehide",()=>stopAudio(true));
// Message times and the day chip. The time lives in an attribute and is drawn
// by CSS, so setting a bubble's text later never removes it.
let lastDay="";
function stamp(el,now=new Date()){
  el.setAttribute("data-time",now.toLocaleTimeString([],{hour:"numeric",minute:"2-digit"}));
  return el;
}
function dayChip(log,now=new Date()){
  const day=now.toDateString();
  if(day===lastDay)return;
  lastDay=day;
  const chip=node("div",now.toLocaleDateString([],{weekday:"short",month:"short",day:"numeric"}),"day");
  chip.setAttribute("role","separator");
  log.append(chip);
}
// Grow the message box with its text, up to about six lines.
function fitQuestion(){
  const q=$("question");
  if(!q.style)return;
  q.style.height="auto";
  q.style.height=Math.min(q.scrollHeight,164)+"px";
}
function node(tag,text,cls){
  const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;
}
function notice(msg=""){$("notice").textContent=msg;$("notice").hidden=!msg}
function connection(ready,message=""){
  connected=ready;
  $("reconnect").hidden=true;
  for(const el of document.querySelectorAll("nav button,[data-tab],#voice,#voiceMode,#finish,#send,#document,#example")){
    el.disabled=!ready;
  }
  if(!ready){
    stopAudio(true);
    $("model").textContent="Not connected";
    notice(message);
  }else if(!tabStorage){
    notice("Tab storage is disabled. Keep the private launch link to reconnect after a reload.");
  }else notice();
}
function disconnected(){
  token="";
  try{sessionStorage.removeItem(sessionKey)}catch{}
  const msg=phone?"Reconnect Tailscale and reopen Aida from your Home Screen.":"This tab is not connected. Copy your draft, then run Aida.command (Mac), Aida.cmd (Windows) or bash run.sh (Linux) again.";
  connection(false,msg);
  return new Error(msg);
}
async function api(action,fields={},file=null){
  if(!token)throw disconnected();
  let resp,body;
  try{
    if(file){
      const payload=new Blob([JSON.stringify(fields),"\n",file],{type:"application/octet-stream"});
      resp=await fetch("/document",{method:"POST",headers:{"X-Aida":token},body:payload});
    }else resp=await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Aida":token},body:JSON.stringify({action,...fields})});
    if(resp.status!==403)body=await resp.json();
  }catch{
    const error=new Error("Connection lost. Delivery is uncertain. Retry checks the connection without repeating your request.");
    connection(false,error.message);
    $("reconnect").hidden=false;
    throw error;
  }
  if(resp.status===403)throw disconnected();
  if(!resp.ok||body.error)throw Error(body.error||"Use the private address in the terminal.");
  if(body.data?.retry){
    resetChat();render(body.data);
    throw Error("Conversation ended and the records changed. Review the refreshed list and retry your edit.");
  }
  return body.data;
}
async function task(fn){
  if(pending)return notice("Wait for the current operation.");
  pending=true;notice();
  try{await fn()}catch(e){notice(e.message)}finally{
    if(muteQueued){
      muteQueued=false;
      try{showVoice(await api("voice",{command:"off"}))}
      catch(e){muteQueued=true;notice("Playback muted locally. "+e.message)}
    }
    pending=false;
  }
}
function button(label,fn){
  const el=node("button",label);el.onclick=()=>task(fn);return el;
}
function resetChat(){
  askCard=null;
  $("continuing").hidden=true;
  stopAudio(true);
  $("messages").replaceChildren($("welcome")||node("p","Ready for a new conversation.","hint"));
  $("messages").firstChild.hidden=false;
  lastDay="";
}
function sourceIdentity(record){
  const p=record.provenance;
  const details=node("details","","lineage");
  details.append(node("summary","Source & identity · Revision "+p.revision));
  const rows=node("dl","");
  function row(label,value){
    rows.append(node("dt",label),node("dd",value||"Not recorded"));
  }
  function event(label,e){
    if(!e)return;
    row(label,e.kind.replaceAll("-"," ")+" · "+(e.ref||"No reference"));
    row(label+" time",e.at);
  }
  row("Memory ID",p.record_id);
  row("Profile ID",p.profile_id);
  row("State",p.status+" · "+p.source_status);
  event("Origin",p.origin);
  if(p.revision>1)event("Latest revision",p.current);
  event("Last support",p.last_support);
  if(p.recorded_source)row("Original source label",p.recorded_source);
  row("Text SHA-256",p.claim_sha256);
  details.append(rows);
  if(p.legacy)details.append(node("small","Legacy record. Revision counting begins at migration; earlier changes are unknown."));
  if(p.imported)details.append(node("small","Imported metadata. Original evidence may not be available here."));
  details.append(node("small","Attribution describes where a record came from. It does not verify its truth or establish review."));
  return details;
}
let auditRows=null;
$("getInventory").onclick=()=>task(async()=>{
  auditRows=await api("provenance");
  $("inventoryText").textContent=JSON.stringify(auditRows,null,2);
  $("inventoryText").hidden=false;
  $("saveInventory").disabled=false;
});
$("saveInventory").onclick=()=>{
  if(!auditRows)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(auditRows,null,2)],{type:"application/json"}));
  const a=node("a","");a.href=url;a.download="aida-memory-metadata.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
};
function sourceCheck(check){
  const panel=node("div","","sourceCheck");
  panel.append(node("strong",check.label));
  if(check.location)panel.append(node("small",check.location));
  panel.append(node("small",check.summary));
  if(!check.interval){
    if(check.location && check.label!=="Unknown source")
      panel.append(node("small","No agreement estimate yet. Send “I confirm” or “I dispute” followed by the exact passage in chat."));
    return panel;
  }
  const [lo,hi]=check.interval;
  panel.append(node("p",`You confirmed ${check.confirmed} of ${check.reviewed} reviewed claims · ${lo}–${hi}% agreement range`));
  const bar=document.createElementNS("http://www.w3.org/2000/svg","svg");
  bar.setAttribute("viewBox","0 0 100 4");
  bar.setAttribute("aria-hidden","true");
  const band=document.createElementNS(bar.namespaceURI,"rect");
  band.setAttribute("x",lo);
  band.setAttribute("width",hi-lo);
  band.setAttribute("height",4);
  bar.append(band);
  panel.append(bar,node("small","Illustrative 95% Wilson range for your agreement with this document. You choose which claims to review, so this cannot establish accuracy."));
  return panel;
}
function render(data){
  state=data;
  auditRows=null;$("inventoryText").textContent="";$("inventoryText").hidden=true;
  $("saveInventory").disabled=true;
  $("facts").replaceChildren();$("beliefs").replaceChildren();$("choices").replaceChildren();
  $("download").disabled=true;$("previewText").hidden=true;
  for(const kind of ["facts","beliefs"]){
    if(!data[kind].length)$(kind).append(node("p",kind==="facts"?"No saved preferences yet.":"No saved conclusions yet."));
    data[kind].forEach((f,i)=>{
      const card=node("div","","card");card.append(node("p",f.text));
      if(kind==="facts"){
        card.append(node("small",f.kind+" · "+f.source));
        card.append(button("Correct",async()=>{
          const text=prompt("Replace this saved fact with:",f.text);
          if(!text||text===f.text)return;
          render(await api("edit",{record_id:f.provenance?.record_id,index:i,text,revision:data.revision}));resetChat();notice("Saved correction. The previous chat has ended.");
        }),button("Forget",async()=>{
          if(!confirm("Remove this active fact? Old snapshots may still contain it."))return;
          render(await api("forget",{record_id:f.provenance?.record_id,index:i,revision:data.revision}));resetChat();notice("Removed from active facts.");
        }));
      }else{
        if(f.source_check)card.append(sourceCheck(f.source_check));
        const d=node("details","");d.append(node("summary","Why Aida holds this"),node("pre",f.why));card.append(d);
      }
      if(f.provenance)card.append(sourceIdentity(f));
      $(kind).append(card);
      const box=node("input","");box.type="checkbox";box.value=f.provenance?.record_id||kind[0]+i;
      box.onchange=()=>{$("download").disabled=true;$("previewText").hidden=true};
      const label=node("label","");label.append(box," "+f.text);$("choices").append(label);
    });
  }
  if(!$("choices").children.length)$("choices").append(node("p","No records to export. You can still open a transfer."));
}
let reviewSnapshot=null;
let lastLookup=null;
function clearLookup(){
  lastLookup=null;
  $("lookupResult").replaceChildren();
  $("lookupTools").hidden=true;
  $("lookupWhy").replaceChildren();
  $("lookupReceipt").textContent="";
  $("lookupVerdict").textContent="";
}
function loadOptions(data){
  const scopes=[...new Set(data.records.filter(r=>r.kind!=="observation").map(r=>r.scope))].sort();
  $("lookupScope").replaceChildren(new Option("All scopes",""),...scopes.map(s=>new Option(s,s)));
  const times=data.events.filter(e=>e.status==="eligible").reverse();
  $("lookupTime").replaceChildren(new Option("Current",""),...times.map(e=>
    new Option("Event "+e.seq+" · "+new Date(e.at).toLocaleString(),e.at)));
}
function displaySelection(data){
  const r=data.receipt, result=$("lookupResult");
  const titles={"selected":"Relevant records","historical selection":"Historical records only",
    "memory disabled":"No lookup requested","clarify scope":"Which scope did you mean?",
    "no relevant memory":"No relevant reviewed memory","historical time required":"Choose a past review time",
    "profile denied":"Profile unavailable"};
  result.append(node("h2",titles[r.outcome]||r.outcome));
  if(r.outcome==="clarify scope")result.append(node("p","Choose a scope or name the records you want to compare."));
  if(r.outcome==="historical time required")result.append(node("p","Choose a recorded event. This shows what had passed review then, not when it was true."));
  if(r.outcome==="memory disabled")result.append(node("p","No records searched. This preview cannot delete or change memory."));
  for(const m of data.matches){
    result.append(node("p",m.scope+" / "+m.property+": "+m.value));
    result.append(node("small",(m.kind==="hypothesis"?"Reviewed hypothesis":"Owner preference")+" · "+m.source+" · revision "+m.revision));
  }
  result.append(node("small",r.selected.length+" selected · 0 sent to chat · 0 cited"));
  const why=$("lookupWhy");
  why.append(node("p",r.mandatory.join(" · ")));
  for(const d of r.decisions){
    const record=reviewSnapshot.records.find(row=>row.ref===d.ref);
    const label=record&&record.kind!=="observation"?record.scope+" / "+record.property+" · rev "+record.revision:"Unreviewed source";
    why.append(node("p",label+": "+d.reason));
    if(d.topic)why.append(node("small","Topic strength "+d.topic[0]+" · property matches "+d.topic[1]+" · value matches "+d.topic[2]+" · activity "+(d.activity?"available":"unknown")));
  }
  $("lookupReceipt").textContent=JSON.stringify(r,null,2);
  $("lookupTools").hidden=false;
}
$("selectForm").oninput=clearLookup;
document.querySelectorAll("[data-sample]").forEach(b=>b.onclick=()=>{
  clearLookup();$("lookup").value=b.dataset.sample;$("lookup").focus();
});
$("selectForm").onsubmit=e=>{
  e.preventDefault();
  task(async()=>{
    if(!reviewSnapshot)throw Error("Refresh the review first.");
    clearLookup();
    const fields={question:$("lookup").value,mode:$("lookupMode").value,scope:$("lookupScope").value,
      as_of:$("lookupTime").value||null,profile:reviewSnapshot.profile,version:reviewSnapshot.version};
    const data=await api("selection",fields);
    if(fields.question!==$("lookup").value||fields.mode!==$("lookupMode").value||
       fields.scope!==$("lookupScope").value||fields.as_of!==($("lookupTime").value||null))return;
    lastLookup={...fields,receipt:data.receipt};displaySelection(data);
  });
};
$("lookupCheck").onclick=()=>task(async()=>{
  const original=lastLookup;
  if(!original)return;
  let verdict;
  try{verdict=await api("selection-check",original)}
  catch(error){clearLookup();throw error}
  if(original!==lastLookup)return;
  if(verdict!=="match"){clearLookup();notice("Receipt: "+verdict+". Refresh review and try again.");return}
  $("lookupVerdict").textContent="Match: the same snapshot, question and policy produced the same receipt.";
});
$("lookupSave").onclick=()=>{
  if(!lastLookup)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(lastLookup.receipt,null,2)],{type:"application/json"}));
  const a=node("a","");a.href=url;a.download="aida-selection.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
};
function reviewCard(r,data){
  const card=node("article","","card");
  card.dataset.status=r.status;
  const example=r.source.startsWith("simulated ")?"EXAMPLE · ":"";
  card.append(node("p",example+r.status.toUpperCase()+" · "+r.kind.toUpperCase()+" · REV "+r.revision,"label"));
  card.append(node("h2",r.kind==="observation"?r.source+" · "+r.id:r.scope+" / "+r.property+": "+r.value));
  card.append(node("p",r.reason));
  for(const group of r.supports){
    const labels=group.map(ref=>{
      const x=data.records.find(v=>v.ref===ref);
      return x?x.property+": "+x.value+" ("+x.status+")":ref;
    });
    card.append(node("small","Support: "+labels.join(" + ")));
  }
  if(r.kind==="preference"&&["eligible","pending"].includes(r.status)){
    card.append(button("Correct",async()=>{
      const value=prompt("New value for "+r.scope+" / "+r.property,r.value);
      if(value&&value.trim()!==r.value)await shadow({op:"correct",target:r.ref,value},data);
    }));
  }
  if(r.status==="disputed"&&r.kind==="preference"){
    card.append(button("Choose this value",async()=>{
      if(confirm("Replace the competing preferences in this scope with this value?"))
        await shadow({op:"resolve",target:r.ref},data);
    }));
  }
  if(["pending","eligible","disputed","suspended"].includes(r.status)){
    card.append(button("Withdraw",async()=>{
      if(confirm("Withdraw this shadow record and suspend conclusions that lose their support? This does not erase history."))
        await shadow({op:"withdraw",target:r.ref},data);
    }));
  }
  if(r.status==="eligible"){
    card.append(button("Propose a conclusion",async()=>{
      const property=prompt("What would this conclusion describe?","Template");
      if(!property)return;
      const value=prompt("Proposed conclusion for "+r.scope+" (not a verified fact):");
      if(value)await shadow({op:"hypothesis",scope:r.scope,property,value,supports:[[r.ref]]},data);
    }));
  }
  if(r.kind==="hypothesis"&&r.status==="pending"){
    const form=node("form","");
    for(const [id,label] of [["reason","Why does the evidence support it?"],["alternative","What is the strongest objection?"],["reopen","What would change this conclusion?"]]){
      const wrap=node("label",label),input=node("input","");
      input.name=id;input.required=true;input.maxLength=500;wrap.append(input);form.append(wrap);
    }
    form.append(node("button","Submit human review","primary"));
    form.onsubmit=e=>{e.preventDefault();task(()=>shadow({op:"review",target:r.ref,challenge:Object.fromEntries(new FormData(form))},data))};
    card.append(form);
  }
  const detail=node("details","","lineage");
  detail.append(node("summary","Evidence & decision"),node("pre",JSON.stringify(r,null,2)));
  card.append(detail);
  return card;
}
async function shadow(change=null,base=reviewSnapshot){
  clearLookup();
  const fields=change?{command:{...change,profile:base.profile,version:base.version}}:{};
  reviewSnapshot=null;
  $("reviewStats").textContent="Checking the review ledger…";
  $("reviewCards").replaceChildren();$("reviewOther").replaceChildren();
  $("reviewHistory").textContent="";$("exportReview").disabled=true;
  let data;
  try{data=await api("shadow",fields)}
  catch(error){$("reviewStats").textContent="No current preview. Refresh before making another decision.";throw error}
  reviewSnapshot=data;
  if(!$("selector").hidden)loadOptions(data);
  const active=data.records.filter(r=>r.kind!=="observation"&&!["duplicate","superseded","withdrawn"].includes(r.status));
  const other=data.records.filter(r=>!active.includes(r));
  $("reviewStats").textContent=data.eligible.length+" eligible · "+active.filter(r=>r.status==="pending").length+" awaiting review · "+active.filter(r=>["suspended","disputed"].includes(r.status)).length+" on hold";
  $("otherCount").textContent="Unreviewed sources and prior versions ("+other.length+")";
  for(const r of active)$("reviewCards").append(reviewCard(r,data));
  for(const r of other)$("reviewOther").append(reviewCard(r,data));
  $("reviewHistory").textContent=JSON.stringify(data.events,null,2);
  $("exportReview").disabled=false;
}
$("reviewRefresh").onclick=()=>task(()=>shadow());
$("preferenceForm").onsubmit=e=>{
  e.preventDefault();
  task(async()=>{
    if(!reviewSnapshot)throw Error("Refresh the review first.");
    await shadow({op:"preference",scope:$("prefScope").value,property:$("prefProperty").value,value:$("prefValue").value});
    $("prefValue").value="";
  });
};
$("exportReview").onclick=()=>{
  if(!reviewSnapshot)return;
  const {profile,policy,version,events}=reviewSnapshot;
  const url=URL.createObjectURL(new Blob([JSON.stringify({profile,policy,version,events},null,2)],{type:"application/json"}));
  const a=node("a","");a.href=url;a.download="aida-shadow-receipts.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
};
let modelState, trackingDownload=null;
function installedName(name){
  const names=modelState.models;
  if(names.includes(name))return name;
  return names.includes(name+":latest")?name+":latest":"";
}
function selectedPair(){
  return {chat:$("chatmodel").value,review:$("reviewmodel").value};
}
function changedPair(){
  const pair=selectedPair();
  $("testModels").disabled=!pair.chat||!pair.review;
  $("save").disabled=$("testModels").disabled||
    (pair.chat===installedName(modelState.chat)&&pair.review===installedName(modelState.review));
  $("sameModel").disabled=!pair.chat||pair.chat===pair.review;
  $("modelResult").textContent="";
}
function populatePair(chat,review){
  $("chatmodel").value=installedName(chat);
  $("reviewmodel").value=installedName(review);
  changedPair();
}
function system(d){
  modelState=d;
  $("reviewTab").hidden=!d.shadow_review;
  $("selector").hidden=$("reviewHeading").hidden=!d.selection_preview;
  if(d.selection_preview)$("reviewLabel").textContent="PHASE C · READ-ONLY SELECTION";
  $("model").textContent=d.chat+" · "+d.backend;
  $("currentPair").textContent="Chat · "+d.chat+"    /    Review · "+d.review;
  $("health").textContent=d.status;$("diag").replaceChildren();
  for(const [k,v] of Object.entries(d)){
    if(["models","status","shadow_review","selection_preview","previous_models","download","document_formats","routing","routing_min_GiB"].includes(k))continue;
    const text=k==="readers"?Object.entries(v).map(([r,ok])=>r+": "+(ok?"ready":"unavailable")).join(" · "):Array.isArray(v)?v.join("\n"):String(v);
    $("diag").append(node("dt",k.replaceAll("_"," ")),node("dd",text));
  }
  for(const role of ["chat","review"]){
    const select=$(role+"model");
    select.replaceChildren(...d.models.map(m=>new Option(m,m)));
    if(d.models.length&&!installedName(d[role]))select.append(new Option("Choose an installed model",""));
    select.onchange=changedPair;
  }
  populatePair(d.chat,d.review);
  const previous=d.previous_models;
  $("previousPair").hidden=$("previousModels").hidden=!previous;
  if(previous){
    const ready=previous.every(installedName);
    $("previousPair").textContent="Previous · "+previous.join(" / ")+(ready?"":" · Install missing models to switch back.");
    $("previousModels").disabled=!ready;
    $("previousModels").onclick=()=>populatePair(...previous);
  }
  $("ollamaDownload").hidden=d.backend!=="ollama";
  routingView(d);
  if(d.download&&!d.download.done)watchDownload(d.download);
}
function savedRouting(){
  const r=modelState.routing||{};
  return {on:!!r.deep_model&&r.deep_model!==modelState.chat,
          deep:installedName(r.deep_model||""),easy:installedName(r.easy_model||"")};
}
function selectedRouting(){
  return {deep:$("routingOn").checked?$("deepmodel").value:"",easy:$("easymodel").value};
}
function routingView(d){
  const r=d.routing||{deep_model:"",easy_model:""};
  const others=d.models.filter(m=>m!==installedName(d.chat));
  $("deepmodel").replaceChildren(new Option("Choose an installed model",""),...others.map(m=>new Option(m,m)));
  $("easymodel").replaceChildren(new Option("None: the chat model answers",""),...others.map(m=>new Option(m,m)));
  const on=savedRouting().on;
  $("routingStatus").textContent=on?"Routing · on · deep "+r.deep_model+(r.easy_model?" · quick replies "+r.easy_model:""):"Routing · off";
  $("routingOn").checked=on;
  $("deepmodel").value=installedName(r.deep_model||"");
  $("easymodel").value=installedName(r.easy_model||"");
  const missing=[r.deep_model,r.easy_model].filter(m=>m&&!installedName(m));
  const short=d.memory_GiB&&d.memory_GiB<d.routing_min_GiB;
  $("routingHint").textContent=[
    missing.length?"Not installed: "+missing.join(", ")+". Aida uses the chat model for those turns until you download them below.":"",
    short?"This computer has about "+d.memory_GiB+" GB of memory. Routing keeps two models loaded and needs about "+d.routing_min_GiB+" GB.":""
  ].filter(Boolean).join(" ");
  for(const id of ["routingOn","deepmodel","easymodel"])$(id).onchange=changedRouting;
  changedRouting();
}
function changedRouting(){
  const on=$("routingOn").checked, pick=selectedRouting(), saved=savedRouting();
  const dirty=on!==saved.on||(on&&(pick.deep!==saved.deep||pick.easy!==saved.easy));
  $("deepmodel").disabled=$("easymodel").disabled=!on;
  $("saveRouting").disabled=!dirty||(on&&!pick.deep);
  $("routingResult").textContent="";
}
$("saveRouting").onclick=()=>task(async()=>{
  const pick=selectedRouting();
  if($("routingOn").checked&&!pick.deep)throw Error("Choose a deep model, or turn routing off.");
  const text=pick.deep?"Route with "+pick.deep+" for hard questions"+(pick.easy?" and "+pick.easy+" for quick replies":"")+"?":"Turn routing off? The chat model answers every message.";
  if(!confirm(text+" Saving ends any open conversation. Your memories are kept."))return;
  system(await api("routing",{...pick,confirmed:true}));resetChat();notice("Routing saved. Your next conversation uses it.");
});
$("sameModel").onclick=()=>populatePair($("chatmodel").value,$("chatmodel").value);
$("testModels").onclick=()=>task(async()=>{
  const pair=selectedPair();
  $("modelResult").textContent="Loading the selection and checking for a reply…";
  try{
    const message=await api("model-test",pair);
    if(pair.chat===$("chatmodel").value&&pair.review===$("reviewmodel").value)
      $("modelResult").textContent=message;
  }catch(e){$("modelResult").textContent=e.message}
});
async function watchDownload(job){
  if(trackingDownload)return;
  trackingDownload=job.name;
  const meter=$("pullMeter"),status=$("pullStatus");
  $("ollamaDownload").open=true;
  $("pullModel").disabled=$("newModel").disabled=true;
  $("stopPull").disabled=false;
  $("stopPull").hidden=meter.hidden=false;
  $("stopPull").onclick=async()=>{
    try{
      await api("download-stop",{name:job.name});
      $("stopPull").disabled=true;
    }catch(e){notice(e.message)}
  };
  try{
    while(!job.done){
      let detail="";
      if(job.total){
        meter.max=job.total;meter.value=job.completed;
        detail=" · "+Math.floor(100*job.completed/job.total)+"% of this layer";
      }else meter.removeAttribute("value");
      status.textContent=$("stopPull").disabled?"Waiting for Ollama to stop…":job.name+" · "+job.stage+detail;
      await new Promise(resolve=>setTimeout(resolve,650));
      job=await api("download-status",{name:job.name});
    }
    if(job.error)throw Error(job.error);
    const pair=selectedPair();
    system(await api("doctor"));
    if(!installedName(job.name))throw Error("Ollama finished. Recheck the list of local models.");
    populatePair(job.name,pair.review||job.name);
    status.textContent=job.name+" downloaded. Test the selection above, then save to switch.";
    $("newModel").value="";
  }catch(e){status.textContent=e.message}
  finally{
    meter.hidden=$("stopPull").hidden=true;
    $("pullModel").disabled=$("newModel").disabled=false;
    trackingDownload=null;
  }
}
$("pullModel").onclick=()=>task(async()=>{
  const name=$("newModel").value.trim();
  if(!name)throw Error("Enter the model tag to download.");
  if(!confirm("Download "+name+" from the Ollama library? This uses the internet and may require several GB. Your current models stay selected until you save."))return;
  const job=await api("model-download",{name,confirmed:true});
  watchDownload(job);
});
document.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>task(async()=>{
  const tab=b.dataset.tab;
  if(tab!=="chat")stopAudio(true);
  if(tab==="system")system(await api("doctor"));
  document.querySelectorAll("section").forEach(s=>s.hidden=s.id!==tab);
  document.querySelectorAll("nav button").forEach(n=>n.dataset.tab===tab?n.setAttribute("aria-current","page"):n.removeAttribute("aria-current"));
  if(tab==="memory"||tab==="transfer")render(await api("state"));
  if(tab==="review")await shadow();
  if(tab!=="transfer")$("key").value="";
}));
function sourcePanel(reply,receipt){
  if(!receipt.excerpts&&receipt.sources.some(s=>s.claim.startsWith("You asked"))){
    const reveal=button("Show excerpts",async()=>{
      const next=await api("recall_excerpts",{receipt});
      reply.textContent=next.answer;
      sourcePanel(reply,next);
    });
    reveal.className="reveal";
    reply.append(reveal,node("small","May show personal text from earlier questions.","hint"));
  }
  const details=node("details","","recall");
  details.append(node("summary","Check sources · "+receipt.sources.length+" references"));
  details.append(node("p","Local records only · No model used. Considered "+receipt.considered+
    " of "+receipt.completed+" completed threads. Times mark the end of a thread, not individual messages."));
  receipt.sources.forEach((s,i)=>{
    const row=node("div","","source");
    row.append(node("b","["+(i+1)+"] "+s.claim),node("div",s.thread_end),
      node("code",s.source),node("code","SHA-256 "+s.sha256));
    details.append(row);
  });
  for(const [reason,n] of Object.entries(receipt.omissions)){
    details.append(node("div",reason+" · "+n));
  }
  details.append(node("p","The check compares these records with the current local files. It cannot prove who wrote them. The JSON includes the excerpts and record IDs shown here."));
  const result=node("div","","verification");
  result.setAttribute("role","status");
  details.append(button("Recheck records",async()=>{
    result.textContent="Checking…";
    const verdict=await api("verify_recall",{receipt});
    result.textContent=({
      match:"Match: this report is reproducible from the current local records.",
      changed:"Records or coverage changed. Ask again for an updated report.",
      invalid:"This report does not match its fingerprint.",
      unsupported:"This report version is not supported."
    })[verdict]||"Unable to verify.";
  }),button("Save audit JSON",()=>{
    const url=URL.createObjectURL(new Blob([JSON.stringify(receipt,null,2)],{type:"application/json"}));
    const a=node("a","");a.href=url;a.download="aida-recall-"+receipt.fingerprint.slice(0,12)+".json";
    a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);
  }),result);
  details.append(node("code",receipt.version+" · Report SHA-256 "+receipt.fingerprint));
  reply.append(details);
}
function readMemoryPackage(file){
  if(!file||file.size>5000000||!file.size)throw Error("Choose a nonempty memory package up to 5 MB.");
  return new Promise((ok,no)=>{const r=new FileReader();r.onerror=()=>no(Error("Unreadable file"));r.onload=()=>ok(r.result.split(",")[1]);r.readAsDataURL(file)});
}
$("example").onclick=()=>{$("question").value="Remember that I prefer short paragraphs."; $("question").focus()};
$("document").onchange=()=>{
  const name=$("document").files[0]?.name||"";
  const review=documentReview&&name;
  $("filename").textContent=name+(review?" · Aida may remember selected passages":"");
  $("clear").hidden=!name;
};
$("clear").onclick=()=>{$("document").value="";$("document").onchange()};
$("question").onkeydown=e=>{if(!phone&&e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("composer").requestSubmit()}};
$("question").oninput=fitQuestion;
const reviewKey="aida.lastReview";
function beginThinking(review,labelText="Aida is thinking…"){
  const status=$("thoughtStatus");
  $("thinking").hidden=false;
  $("send").disabled=true;
  if(!review){
    const label=node("span",labelText,"readingTitle");
    label.setAttribute("role","status");
    status.replaceChildren(label);
    return;
  }
  const panel=node("div","","reading");
  const title=node("span","Uploading document…","readingTitle");
  const percent=node("span","","readingPercent"),line=node("div","","bar");
  line.append(title,percent);
  const track=node("div","","readingTrack"),meter=node("progress","");
  title.setAttribute("role","status");
  meter.setAttribute("aria-label","Document review");
  track.append(meter);
  const details=node("div","","bar"),detail=node("span","","readingDetail");
  const stop=node("button","Stop review");
  stop.hidden=true;
  details.append(detail,stop);
  panel.append(line,track,details);
  status.replaceChildren(panel);
  return {title,percent,meter,detail,stop};
}

function endThinking(){
  $("thinking").hidden=true;
  $("thoughtStatus").replaceChildren();
  $("send").disabled=!connected;
  const log=$("messages");
  log.scrollTop=log.scrollHeight;
}

async function watchReview(job,panel){
  const {title,percent,meter,detail,stop}=panel;
  const id=job.id;
  let stopping=false;
  stop.onclick=async()=>{
    stop.disabled=true;
    try{
      const response=await api("review-stop",{id});
      stopping=response.stopping;
      if(stopping)title.textContent="Stopping after the current step…";
    }catch(e){notice(e.message);stop.disabled=false}
  };
  while(!job.done){
    const {stage,completed,total,unit,elapsed,idle=0}=job;
    const label=stopping||job.stopping?"Stopping after the current step…":stage;
    if(title.textContent!==label)title.textContent=label;
    meter.setAttribute("aria-label",stage);
    let count="";
    if(total){
      meter.max=total;
      meter.value=completed;
      percent.textContent=Math.floor(100*completed/total)+"%";
      count=completed.toLocaleString()+" of "+total.toLocaleString()+" "+unit+" · ";
    }else{
      meter.removeAttribute("value");
      percent.textContent="";
    }
    if(!total&&completed)count=completed.toLocaleString()+" "+unit+" · ";
    const quiet=idle>=30?" · No new update for "+idle+"s":"";
    detail.textContent=count+Math.floor(elapsed/60)+"m "+String(elapsed%60).padStart(2,"0")+"s total elapsed"+quiet;
    stop.hidden=!job.cancellable||job.stopping;
    await new Promise(resolve=>setTimeout(resolve,500));
    job=await api("review-status",{id});
  }
  try{sessionStorage.setItem(reviewKey,id)}catch{}
  if(job.error)throw Error(job.error);
  return job.answer;
}
// ---- When Aida is stuck she asks for the user's view (not on the phone yet). ----
// She weighs after replying, on the server, without holding up the next
// message. This watches for her question and shows it in the thread.
let askWatch=false,askShown=0,askCard=null;
async function watchAsk(){
  if(askWatch||phone)return;
  askWatch=true;
  try{
    for(;;){
      const ask=await api("ask-status");
      if(ask.state==="asking")return showAsk(ask);
      if(ask.state!=="weighing")return;
      await new Promise(resolve=>setTimeout(resolve,2000));
    }
  }catch{}finally{askWatch=false}
}
function closeAsk(note=""){
  if(!askCard)return;
  askCard.controls.remove();
  if(note)askCard.card.append(node("p",note,"askNote"));
  askCard=null;
}
function showAsk(ask){
  if(ask.id===askShown||!ask.question)return;
  closeAsk();
  askShown=ask.id;
  const log=$("messages"),card=stamp(node("div","","bubble ask"));
  card.setAttribute("role","group");
  card.setAttribute("aria-label","Aida asks for your view");
  const controls=node("div","","askControls"),box=node("textarea","");
  box.rows=2;
  box.setAttribute("aria-label",ask.followup?"Your reason":"Your view");
  box.placeholder=ask.followup?"Your reason (optional)":"How do you see it?";
  const row=node("div","","askRow");
  const send=async(fields,mine)=>{
    closeAsk();
    log.append(stamp(node("div",mine,"bubble mine")));
    beginThinking(false,"Aida is weighing your view…");
    log.scrollTop=log.scrollHeight;
    try{
      const result=await api("ask-answer",{id:ask.id,...fields});
      if(result.say)log.append(stamp(node("div",result.say,"bubble")));
      if(result.state==="asking")showAsk(result);
    }finally{endThinking()}
  };
  const differ=button(ask.followup?"Send reason":"Send my view",async()=>{
    const text=box.value.trim();
    if(!text)throw Error("Write your view first.");
    await send({text},text);
  });
  if(ask.followup){
    row.append(differ,button("Take my yes as-is",()=>send({text:"",as_is:true},"No further reason.")));
  }else{
    box.hidden=differ.hidden=true;
    const agree=button("I agree",()=>send({text:"yes"},"I agree."));
    const open=node("button","I see it differently");
    open.onclick=()=>{box.hidden=differ.hidden=false;open.hidden=agree.hidden=true;box.focus?.()};
    const skip=button("Skip",async()=>{
      closeAsk("Skipped.");
      await api("ask-answer",{id:ask.id,skip:true});
    });
    row.append(agree,open,differ,skip);
  }
  controls.append(box,row);
  card.append(node("p",ask.followup?"ONE FOLLOW-UP":"I’M UNSURE, AND I’D VALUE YOUR VIEW","label"),
              node("p",ask.question,"askText"),controls);
  askCard={card,controls};
  if($("welcome"))$("welcome").hidden=true;
  log.append(card);
  log.scrollTop=log.scrollHeight;
}
function present(answer,reply){
  reply.textContent=typeof answer==="string"?answer:answer.text;
  stamp(reply);
  if(answer.recall&&!phone)sourcePanel(reply,answer.recall);
  if(typeof answer!=="string")showVoice(answer);
}
async function resumeReview(id){
  try{if(sessionStorage.getItem(reviewKey)===id)return}catch{}
  const log=$("messages"),reply=node("div","","bubble");
  const job=await api("review-status",{id});
  $("welcome").hidden=true;
  dayChip(log);
  if(job.filename)log.append(node("div",job.filename,"bubble mine"));
  log.append(reply);
  try{
    const panel=beginThinking(true);
    log.scrollTop=log.scrollHeight;
    present(await watchReview(job,panel),reply);
  }catch(e){reply.textContent=e.message}
  finally{endThinking()}
}
$("composer").onsubmit=e=>{e.preventDefault();if(!connected)return;task(async()=>{
  const file=$("document").files[0];
  const draft=$("question").value.trim();
  if(!file&&!draft)return;
  const text=draft||"Read this document and summarize the main points.";
  if(file&&!documentLimit)throw Error("Restart the Aida launcher to enable full document review.");
  if(file&&(!file.size||file.size>documentLimit))throw Error("Choose a nonempty document up to "+documentLimit/2**20+" MB.");
  stopAudio(true);
  const user=stamp(node("div",(file?file.name+"\n":"")+text,"bubble mine")),reply=node("div","","bubble");
  const log=$("messages");if($("welcome"))$("welcome").hidden=true;
  dayChip(log);
  log.append(user,reply);
  // The message now lives in the thread, so it leaves the composer at once.
  // The file stays selected but out of sight until the server has it.
  $("question").value="";fitQuestion();
  $("composer").setAttribute("data-sending","");
  try{
    const panel=beginThinking(!!file);
    log.scrollTop=log.scrollHeight;
    const open=askCard;
    const answer=file?await watchReview(await api("chat",{text,filename:file.name,ask:!phone},file),panel)
                     :await api("chat",{text,voiceUI:true,ask:!phone});
    present(answer,reply);
    // A new message while her question was open skips it (the server agrees).
    if(open&&askCard===open)closeAsk("Skipped.");
    if(answer.weighing)watchAsk();
    if($("document").files[0]===file)$("clear").click();
  }catch(err){
    // Not delivered: put the draft back, ahead of anything typed meanwhile.
    const typed=$("question").value;
    $("question").value=draft+(draft&&typed.trim()?"\n\n":"")+typed;fitQuestion();
    if(!connected){user.remove();reply.remove();if($("welcome"))$("welcome").hidden=false}
    else reply.textContent=file?err.message:"No answer received. Your message is back in the box below.";
    throw err;
  }
  finally{$("composer").removeAttribute("data-sending");endThinking()}
})};
$("finish").onclick=()=>task(async()=>{
  stopAudio(true);
  beginThinking(false,phone?"Saving the session and quitting Aida…":"Finishing the session…");
  $("finish").disabled=true;
  const started=Date.now();
  const timer=phone?setInterval(()=>{
    const elapsed=Math.floor((Date.now()-started)/1000);
    $("thoughtStatus").firstChild.textContent="Saving the session and quitting Aida… "+elapsed+"s";
  },1000):null;
  try{
    const finished=await api("finish");
    if(!phone)render(finished);
    resetChat();
    if(phone&&finished?.quitting){
      phoneStopped=true;
      muteQueued=false;
      connection(false,"Session saved. Aida is quitting. Reopen Aida from the Mac Dock or log in again to reconnect.");
      $("chat").hidden=true;
      $("reconnect").hidden=false;
    }else notice(phone?"Session ended.":"Session ended. Check Memory for saved changes.");
  }finally{
    clearInterval(timer);
    endThinking();
    $("finish").disabled=!connected;
  }
});
$("newfact").onsubmit=e=>{e.preventDefault();task(async()=>{render(await api("add",{text:$("fact").value,revision:state.revision}));$("fact").value="";resetChat();notice("Saved to local memory.")})};
$("refresh").onclick=()=>task(async()=>system(await api("doctor")));
$("save").onclick=()=>task(async()=>{
 if(!$("chatmodel").value||!$("reviewmodel").value)throw Error("Choose both models.");
 const pair=selectedPair();
 if(!confirm("Use "+pair.chat+" for chat and "+pair.review+" for review? Saving ends any open conversation. Your memories are kept."))return;
 system(await api("models",{...pair,confirmed:true}));resetChat();notice("Models saved. Your next conversation uses these settings.");
});
const selection=()=>({ids:Array.from(document.querySelectorAll("#choices input:checked"),e=>e.value),revision:state.revision});
$("preview").onclick=()=>task(async()=>{
  previewed=selection();
  const text=await api("preview",previewed);
  if(JSON.stringify(previewed)!==JSON.stringify(selection()))throw Error("Selection changed. Preview again.");
  $("previewText").textContent=text;$("previewText").hidden=false;$("download").disabled=false;
});
$("download").onclick=()=>task(async()=>{
 const key=$("key").value;
 if(key.length<12)throw Error("Use at least 12 characters. Save your passphrase separately.");
 if(JSON.stringify(previewed)!==JSON.stringify(selection()))throw Error("Preview the current selection first.");
 const bytes=atob(await api("export",{...previewed,key}));
 const url=URL.createObjectURL(new Blob([Uint8Array.from(bytes,c=>c.charCodeAt(0))]));
 const a=node("a","");a.href=url;a.download="aida-memory.aida";a.click();setTimeout(()=>URL.revokeObjectURL(url),3000);$("key").value="";
});
$("package").onchange=$("key").oninput=()=>{$("restore").disabled=true;$("importText").hidden=true};
const imported=async()=>({file:await readMemoryPackage($("package").files[0]),key:$("key").value});
$("inspect").onclick=()=>task(async()=>{$("importText").textContent=await api("inspect",await imported());$("importText").hidden=false;$("restore").disabled=false});
$("restore").onclick=()=>task(async()=>{
 if(!confirm("Create a new local memory database? Your current database stays active."))return;
 notice(await api("import",{...await imported(),name:$("profile").value,confirmed:true}));$("key").value="";$("restore").disabled=true;
});
async function connect(){
  if(!token){disconnected();return}
  connection(false,"Connecting to local Aida…");
  try{
    const status=await api("doctor");
    documentLimit=status.document_limit||0;
    documentReview=!!status.document_review_enabled;
    if(documentLimit){
      const help="Documents up to "+documentLimit/2**20+" MB · "+(status.document_formats||[]).join(", ");
      $("fileTypes").textContent=help+" · Linux files such as syslog, messages, hosts and fstab";
      $("document").title=help;
      $("document").parentElement?.setAttribute("title",help);
    }
    if(phone)$("model").textContent=status.chat;
    else system(status);
    $("continuing").hidden=!status.active_session;
    try{
      showVoice(await api("voice",{command:"status"}));
      $("voice").hidden=false;
    }catch(error){
      // Old preview processes may serve updated static files before restart.
      if(error.message!=="Unknown operation")throw error;
      $("voice").hidden=true;
    }
    if(phoneStopped){
      phoneStopped=false;
      $("chat").hidden=false;
    }
    connection(true);
    if(status.ask&&status.ask.state!=="idle")watchAsk();
    if(status.review_id)await task(()=>resumeReview(status.review_id));
    if(status.shadow_review&&!pending)$("reviewTab").click();
  }catch(error){
    if(token){
      connection(false,phone?"Check that Tailscale is connected and your Mac is awake with Aida open. Then retry.":"Aida is unavailable. Check the local launcher, then retry. "+error.message);
      $("reconnect").hidden=false;
    }
  }
}
$("reconnect").onclick=connect;
if(phone){
  // iOS may resume a suspended Home Screen app instead of loading it again.
  // Probe only on return. Never replay an earlier chat or quit request.
  document.addEventListener("visibilitychange",()=>{
    if(!document.hidden && phoneStopped && !pending && !$("reconnect").hidden)connect();
  });
}
connect();

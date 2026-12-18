"use strict";
const $=id=>document.getElementById(id);
const token=location.hash.slice(1);
history.replaceState(null,"","/");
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
function node(tag,text,cls){
  const e=document.createElement(tag);e.textContent=text;if(cls)e.className=cls;return e;
}
function notice(msg=""){$("notice").textContent=msg;$("notice").hidden=!msg}
async function api(action,fields={}){
  if(!token)throw Error("Reopen the private address in your terminal.");
  const resp=await fetch("/api",{method:"POST",headers:{"Content-Type":"application/json","X-Aida":token},body:JSON.stringify({action,...fields})});
  const body=await resp.json();
  if(!resp.ok)throw Error(body.error||"Use the private address in the terminal.");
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
  stopAudio(true);
  $("messages").replaceChildren($("welcome")||node("p","Ready for a new conversation.","hint"));
  $("messages").firstChild.hidden=false;
}
function render(data){
  state=data;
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
          render(await api("edit",{index:i,text,revision:data.revision}));resetChat();notice("Saved correction. The previous chat has ended.");
        }),button("Forget",async()=>{
          if(!confirm("Remove this active fact? Old snapshots may still contain it."))return;
          render(await api("forget",{index:i,revision:data.revision}));resetChat();notice("Removed from active facts.");
        }));
      }else{
        const d=node("details","");d.append(node("summary","Why Aida holds this"),node("pre",f.why));card.append(d);
      }
      $(kind).append(card);
      const box=node("input","");box.type="checkbox";box.value=kind[0]+i;
      box.onchange=()=>{$("download").disabled=true;$("previewText").hidden=true};
      const label=node("label","");label.append(box," "+f.text);$("choices").append(label);
    });
  }
  if(!$("choices").children.length)$("choices").append(node("p","No records to export. You can still open a transfer."));
}
function system(d){
  $("model").textContent=d.chat+" · "+d.backend;
  $("health").textContent=d.status;$("diag").replaceChildren();
  for(const [k,v] of Object.entries(d)){
    if(["models","status"].includes(k))continue;
    const text=k==="readers"?Object.entries(v).map(([r,ok])=>r+": "+(ok?"ready":"unavailable")).join(" · "):Array.isArray(v)?v.join("\n"):String(v);
    $("diag").append(node("dt",k.replaceAll("_"," ")),node("dd",text));
  }
  for(const role of ["chat","review"]){
    const select=$(role+"model");
    select.replaceChildren(...d.models.map(m=>new Option(m,m)));
    select.value=d.models.includes(d[role])?d[role]:d[role]+":latest";
  }
  $("save").disabled=!d.models.length;
}
document.querySelectorAll("[data-tab]").forEach(b=>b.onclick=()=>task(async()=>{
  const tab=b.dataset.tab;
  if(tab!=="chat")stopAudio(true);
  document.querySelectorAll("section").forEach(s=>s.hidden=s.id!==tab);
  document.querySelectorAll("nav button").forEach(n=>n.dataset.tab===tab?n.setAttribute("aria-current","page"):n.removeAttribute("aria-current"));
  if(tab==="memory"||tab==="transfer")render(await api("state"));
  if(tab==="system")system(await api("doctor"));
  if(tab!=="transfer")$("key").value="";
}));
function read(file){
  if(!file||file.size>5000000||!file.size)throw Error("Choose a nonempty file up to 5 MB.");
  return new Promise((ok,no)=>{const r=new FileReader();r.onerror=()=>no(Error("Unreadable file"));r.onload=()=>ok(r.result.split(",")[1]);r.readAsDataURL(file)});
}
$("example").onclick=()=>{$("question").value="Remember that I prefer short paragraphs."; $("question").focus()};
$("document").onchange=()=>{$("filename").textContent=$("document").files[0]?.name||"";$("clear").hidden=!$("filename").textContent};
$("clear").onclick=()=>{$("document").value="";$("document").onchange()};
$("question").onkeydown=e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing){e.preventDefault();$("composer").requestSubmit()}};
$("composer").onsubmit=e=>{e.preventDefault();task(async()=>{
  const text=$("question").value.trim();if(!text)return;
  stopAudio(true);
  const file=$("document").files[0],payload=file?{file:await read(file),filename:file.name}:{};
  const user=node("div",(file?file.name+"\n":"")+text,"bubble mine"),reply=node("div","Aida is reading…","bubble");
  const log=$("messages");if($("welcome"))$("welcome").hidden=true;
  log.append(user,reply);log.scrollTop=log.scrollHeight;$("send").disabled=true;
  try{
    const answer=await api("chat",{text,...payload,voiceUI:true});
    reply.textContent=typeof answer==="string"?answer:answer.text;
    if(typeof answer!=="string")showVoice(answer);
    if($("question").value.trim()===text)$("question").value="";
    $("clear").click();
  }catch(err){reply.textContent="No answer received. Your draft is still available.";throw err}
  finally{$("send").disabled=false;log.scrollTop=log.scrollHeight}
})};
$("finish").onclick=()=>task(async()=>{stopAudio(true);notice("Finishing the session…");render(await api("finish"));resetChat();notice("Session ended. Check Memory for saved changes.")});
$("newfact").onsubmit=e=>{e.preventDefault();task(async()=>{render(await api("add",{text:$("fact").value,revision:state.revision}));$("fact").value="";resetChat();notice("Saved to local memory.")})};
$("refresh").onclick=()=>task(async()=>system(await api("doctor")));
$("save").onclick=()=>task(async()=>{
 if(!$("chatmodel").value||!$("reviewmodel").value)throw Error("Choose both models.");
 system(await api("models",{chat:$("chatmodel").value,review:$("reviewmodel").value}));resetChat();notice("Models saved. Your next conversation uses these settings.");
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
const imported=async()=>({file:await read($("package").files[0]),key:$("key").value});
$("inspect").onclick=()=>task(async()=>{$("importText").textContent=await api("inspect",await imported());$("importText").hidden=false;$("restore").disabled=false});
$("restore").onclick=()=>task(async()=>{
 if(!confirm("Create a new local memory database? Your current database stays active."))return;
 notice(await api("import",{...await imported(),name:$("profile").value,confirmed:true}));$("key").value="";$("restore").disabled=true;
});
task(async()=>{
  system(await api("doctor"));
  showVoice(await api("voice",{command:"status"}));
});

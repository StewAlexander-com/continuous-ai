// Exercise the actual UI startup and submit handlers using only synthetic state.
const assert=require("node:assert/strict");
const vm=require("node:vm");
const fs=require("node:fs");
const path=require("node:path");
const test=require("node:test");
const source=fs.readFileSync(path.join(__dirname,"app.js"),"utf8");
const turn=()=>new Promise(resolve=>setImmediate(resolve));

async function page(store,hash="",mode="ok",phone=false){
  const events={};
  const calls=[],elements=new Map(),created=[];
  const element=()=>({value:"",textContent:"",files:[],children:[],
    get firstChild(){return this.children[0]},
    append(...els){this.children.push(...els)},replaceChildren(...els){this.children=els},
    remove(){},setAttribute(k,v){this[k]=v},removeAttribute(k){delete this[k]},click(){this.onclick?.()}});
  const get=id=>{
    if(!elements.has(id))elements.set(id,element());
    return elements.get(id);
  };
  const location={hash};
  let release;
  get("thinking").hidden=true;
  const ctx={setInterval,clearInterval,Option:class{constructor(text,value){this.text=text;this.value=value}},confirm:()=>mode==="routing-confirm",location,Blob,setTimeout:fn=>setImmediate(fn),window:{addEventListener(){}},history:{replaceState(_,__,url){
    assert.equal(url,"/"); location.hash="";
  }},document:{
    documentElement:{hasAttribute:attr=>phone&&attr==="data-phone"},
    querySelector:get,addEventListener:(key,fn)=>events[key]=fn,
    getElementById:get,createElement:tag=>{const el=element();created.push([tag,el]);return el},
    createElementNS:(namespaceURI,tag)=>{const el={...element(),namespaceURI};created.push([tag,el]);return el},
    querySelectorAll:s=>s.includes("#send")?[get("send"),get("voice")]:[]
  },sessionStorage:{
    getItem:k=>store.get(k),setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)
  },fetch:async (url,opts)=>{
    if(url==="/document"){
      calls.push(["document",opts.headers["X-Aida"],opts.body]);
      if(mode==="reviewing"||mode==="generating")return new Response(JSON.stringify({data:{
        id:"test",stage:"Reading text",completed:4,total:10,unit:"characters",elapsed:65,cancellable:true
      }}));
      return new Response(JSON.stringify({data:{id:"test",done:true,answer:{text:"Saved",enabled:false}}}));
    }
    const action=JSON.parse(opts.body).action;
    calls.push([action,opts.headers["X-Aida"],JSON.parse(opts.body)]);
    if(mode==="hold"&&action==="chat")await new Promise(resolve=>{release=resolve});
    if(mode==="offline"||(mode==="lost"&&action==="chat"))throw Error("Offline");
    const status=mode==="expired"||mode==="expireOnSend"&&action==="chat"?403:200;
    const data=phone&&action==="finish"?{quitting:true}:
      action==="doctor"&&mode==="ask-reload"?{models:[],document_limit:7*2**20,document_review_enabled:true,chat:"local",review:"local",
        ask:{state:"asking",id:4,question:"I'm leaning toward: A"}}:
      action==="doctor"&&mode.startsWith("routing")?
      {backend:"ollama",models:["qwen3:30b-a3b","gemma3:4b","qwen3.8:27b"],chat:"qwen3:30b-a3b",review:"gemma3:4b",
       routing:mode==="routing-off"?{deep_model:"",easy_model:""}:{deep_model:"qwen3.8:27b",easy_model:"gemma3:4b"},
       memory_GiB:mode==="routing-off"?16:32,routing_min_GiB:32}:
      action==="doctor"&&mode==="models"?
      {backend:"ollama",models:["small:latest","old","new"],chat:"new",review:"small",previous_models:["old","small"]}:
      action==="review-status"&&mode==="generating"&&calls.length===4?
        {id:"test",stage:"Waiting for model",completed:0,total:0,unit:"",elapsed:314,idle:35,cancellable:false}:
      action==="review-status"&&mode==="generating"&&calls.length===5?
        {id:"test",stage:"Writing reply",completed:52,total:0,unit:"draft characters",elapsed:315,idle:0,cancellable:false}:
      action==="review-status"?{done:true,answer:{text:"Done",enabled:false}}:
      action==="doctor"?{models:[],document_limit:7*2**20,document_review_enabled:true,chat:"local",review:"local",active_session:mode==="active"}:
      action==="chat"&&mode==="ask"?{text:"reply",enabled:false,weighing:true}:
      action==="ask-status"?{state:"asking",id:1,question:"I'm leaning toward: A\nDo you agree, or do you see it differently?"}:
      action==="ask-answer"&&JSON.parse(opts.body).id===1&&JSON.parse(opts.body).text==="yes"?
        {state:"asking",id:2,followup:true,question:"You agree. Is there a specific reason?",say:""}:
      action==="ask-answer"?{state:"idle",id:2,question:"",say:"Thank you. I've kept that as a view we reached together."}:
      action==="chat"?{text:"reply",enabled:false}:{enabled:false,mode:"normal"};
    return {status,ok:status===200,json:async()=>({data})};
  }};
  vm.runInNewContext(source,ctx);
  await turn();
  return {calls,get,created,location,events,release:()=>release(),render:ctx.render,online(){mode="ok"},async send(){
    get("question").value="Synthetic draft";
    get("composer").onsubmit({preventDefault(){}});
    await turn();
  }};
}

test("the thinking bar spans the request and clears after success or failure",async()=>{
  const p=await page(new Map(),"#fixture","hold");
  assert.equal(p.get("thinking").hidden,true);
  await p.send();
  assert.equal(p.get("thinking").hidden,false);
  assert.equal(p.get("thoughtStatus").children[0].textContent,"Aida is thinking…");
  assert.equal(p.get("thoughtStatus").children[0].role,"status");
  p.release();
  await turn();
  assert.equal(p.get("thinking").hidden,true);
  assert.equal(p.get("thoughtStatus").children.length,0);
  for(const mode of ["lost","expireOnSend"]){
    const broken=await page(new Map(),"#fixture",mode);
    await broken.send();
    assert.equal(broken.get("thinking").hidden,true);
    assert.equal(broken.get("send").disabled,true);
  }
});

test("a sent message leaves the box at once and returns only if it fails",async()=>{
  const p=await page(new Map(),"#fixture","hold");
  await p.send();
  assert.equal(p.get("question").value,"");
  assert.equal(p.get("messages").children.filter(x=>x.textContent==="Synthetic draft").length,1);
  p.get("question").value="Next thought";
  p.release();
  await turn();
  assert.equal(p.get("question").value,"Next thought");
  assert.equal("data-sending" in p.get("composer"),false);
  const broken=await page(new Map(),"#fixture","lost");
  await broken.send();
  assert.equal(broken.get("question").value,"Synthetic draft");
});
test("a reopened tab explicitly identifies a continuing session",async()=>{
  assert.equal((await page(new Map(),"#new")).get("continuing").hidden,true);
  assert.equal((await page(new Map(),"#again","active")).get("continuing").hidden,false);
});
test("launch, reload and send once; a new launch replaces the old capability",async()=>{
  const store=new Map();
  const first=await page(store,"#fixture-one");
  assert.equal(first.location.hash,"");
  const reload=await page(store);
  assert.equal(reload.get("send").disabled,false);
  await reload.send();
  assert.deepEqual(reload.calls.map(x=>x[0]),["doctor","voice","chat"]);
  assert.ok(reload.calls.every(x=>x[1]==="fixture-one"));
  assert.equal(reload.get("question").value,"");
  const renewed=await page(store,"#fixture-two");
  assert.equal(renewed.calls[0][1],"fixture-two");
});
test("no launch or expired authorization blocks submission; keep draft",async()=>{
  for(const mode of ["bare","expired","expireOnSend"]){
    const store=new Map();
    const p=await page(store,mode==="bare"?"":"#fixture",mode);
    await p.send();
    assert.equal(store.size,0);
    assert.equal(p.get("send").disabled,true);
    assert.equal(p.get("question").value,"Synthetic draft");
    assert.match(p.get("notice").textContent,/not connected/);
    assert.equal(p.calls.filter(x=>x[0]==="chat").length,mode==="expireOnSend"?1:0);
  }
});
test("manual reconnect only checks readiness; it never resends the draft",async()=>{
  const p=await page(new Map(),"#fixture","offline");
  await p.send();assert.equal(p.get("send").disabled,true);
  p.online();p.get("reconnect").onclick();await turn();
  assert.equal(p.get("send").disabled,false);
  assert.equal(p.get("question").value,"Synthetic draft");
  assert.equal(p.calls.some(x=>x[0]==="chat"),false);
});
test("loss during send leaves delivery uncertain without repeating the turn",async()=>{
  const p=await page(new Map(),"#fixture","lost");
  await p.send();
  assert.equal(p.get("send").disabled,true);
  assert.equal(p.get("reconnect").hidden,false);
  assert.match(p.get("notice").textContent,/uncertain/);
  p.online();p.get("reconnect").onclick();await turn();
  assert.equal(p.get("send").disabled,false);
  assert.equal(p.get("question").value,"Synthetic draft");
  assert.equal(p.calls.filter(x=>x[0]==="chat").length,1);
});

test("PDF uses raw upload and server size limit, keeping the draft on rejection",async()=>{
  const p=await page(new Map(),"#fixture");
  const limit=7*2**20;
  const file=size=>Object.assign(new Blob([new Uint8Array(size)]),{name:"Atlas.PDF"});
  for(const size of [0,limit+1]){
    p.get("document").files=[file(size)];
    await p.send();
    assert.match(p.get("notice").textContent,/document up to 7 MB/);
    assert.equal(p.get("question").value,"Synthetic draft");
    assert.equal(p.calls.length,2);
  }
  p.get("document").files=[file(limit)];
  await p.send();
  assert.deepEqual(p.calls[2].slice(0,2),["document","fixture"]);
  const blob=p.calls[2][2];
  const line=await blob.slice(0,blob.size-limit).text();
  assert.equal(JSON.parse(line).filename,"Atlas.PDF");
  assert.equal(line.at(-1),"\n");
  assert.equal(p.get("question").value,"");
});

test("a CSV review shows real progress and polls without uploading again",async()=>{
  const p=await page(new Map(),"#fixture","reviewing");
  p.get("document").files=[Object.assign(new Blob(["a,b"]),{name:"data.csv"})];
  await p.send();
  const meter=p.created.find(([tag])=>tag==="progress")[1];
  assert.equal(meter.max,10);
  assert.equal(meter.value,4);
  assert.ok(p.created.some(([,el])=>el.textContent==="40%"));
  assert.ok(p.created.some(([,el])=>el.textContent.includes("1m 05s total elapsed")));
  await turn();
  assert.deepEqual(p.calls.map(([action])=>action),["doctor","voice","document","review-status"]);
  assert.equal(p.get("question").value,"");
});


test("reply activity replaces the old percentage, warns on silence and completes once",async()=>{
  const p=await page(new Map(),"#fixture","generating");
  p.get("document").files=[Object.assign(new Blob(["a,b"]),{name:"data.csv"})];
  await p.send();
  assert.equal(p.get("thinking").hidden,false);
  const part=cls=>p.created.find(([,el])=>el.className===cls)[1];
  const meter=p.created.find(([tag])=>tag==="progress")[1];
  assert.equal(meter.value,4);
  await turn();
  assert.equal(part("readingTitle").textContent,"Waiting for model");
  assert.equal(meter.value,undefined);
  assert.equal(part("readingPercent").textContent,"");
  assert.match(part("readingDetail").textContent,/5m 14s total elapsed · No new update for 35s/);
  assert.equal(p.created.find(([,el])=>el.textContent==="Stop review")[1].hidden,true);
  await turn();
  assert.equal(meter["aria-label"],"Writing reply");
  assert.equal(part("readingDetail").textContent,"52 draft characters · 5m 15s total elapsed");
  assert.equal(part("readingPercent").textContent,"");
  await turn();
  assert.equal(p.calls.filter(([action])=>action==="document").length,1);
  assert.equal(p.get("send").disabled,false);
  assert.equal(p.get("thinking").hidden,true);
  assert.ok(p.created.some(([,el])=>el.textContent==="Done"));
});

test("every supported attachment discloses automatic memory review",async()=>{
  const p=await page(new Map(),"#fixture");
  for(const extension of ["pdf","docx","txt","csv","md","json","py","log","yaml","yml","xml","jsonl","tsv",
                          "xlsx","pptx","ods","epub","msg","eml","rtf","html","png","log.gz"]){
    p.get("document").files=[{name:"notes."+extension}];
    p.get("document").onchange();
    assert.match(p.get("filename").textContent,/may remember selected passages/);
  }
  p.get("document").files=[];
  p.get("document").onchange();
  assert.equal(p.get("filename").textContent,"");
});

test("document memory draws the agreement interval only with feedback",async()=>{
  const p=await page(new Map(),"#fixture");
  const check={location:"survey.pdf, p. 2",label:"Limited sourcing details",
    summary:"Origin unverified.",interval:null};
  const data={facts:[],beliefs:[{text:"Example",why:"Source",source_check:check}]};
  p.render(data);
  assert.ok(p.created.some(([,e])=>e.textContent.includes("No agreement estimate")));
  assert.ok(!p.created.some(([tag])=>tag==="rect"));
  Object.assign(check,{interval:[9,91],confirmed:1,reviewed:2});
  p.render(data);
  const rect=p.created.find(([tag])=>tag==="rect")[1];
  assert.deepEqual([rect.x,rect.width],[9,82]);
  assert.ok(p.created.some(([,e])=>e.textContent.includes("9–91% agreement range")));
});

test("model selection and previous pair stay unsaved until confirmation",async()=>{
  const {calls,get}=await page(new Map(),"#models","models");
  assert.equal(get("chatmodel").value,"new");
  assert.equal(get("reviewmodel").value,"small:latest");
  assert.equal(get("save").disabled,true);
  get("sameModel").click();
  assert.equal(get("reviewmodel").value,"new");
  get("previousModels").click();
  assert.equal(get("chatmodel").value,"old");
  assert.equal(get("reviewmodel").value,"small:latest");
  assert.equal(get("save").disabled,false);
  get("save").click();
  await turn();
  get("newModel").value="another:3b";
  get("pullModel").click();
  await turn();
  assert.deepEqual(calls.map(c=>c[0]),["doctor","voice"]);
});


test("routing shows the saved models and stays unsaved until something changes",async()=>{
  const {calls,get}=await page(new Map(),"#routing","routing");
  assert.match(get("routingStatus").textContent,/on · deep qwen3.8:27b · quick replies gemma3:4b/);
  assert.equal(get("routingOn").checked,true);
  assert.equal(get("deepmodel").value,"qwen3.8:27b");
  assert.equal(get("easymodel").value,"gemma3:4b");
  assert.equal(get("saveRouting").disabled,true,"nothing changed yet");
  assert.ok(!get("deepmodel").children.some(o=>o.value==="qwen3:30b-a3b"),"the chat model is not offered as deep");
  assert.equal(get("routingHint").textContent,"");
  get("easymodel").value="";get("easymodel").onchange();
  assert.equal(get("saveRouting").disabled,false);
  get("saveRouting").click();await turn();
  assert.ok(!calls.some(c=>c[0]==="routing"),"declining the confirmation saves nothing");
});
test("turning routing on needs a deep model; small machines are warned",async()=>{
  const {get}=await page(new Map(),"#routing","routing-off");
  assert.match(get("routingStatus").textContent,/off/);
  assert.equal(get("deepmodel").disabled,true);
  assert.match(get("routingHint").textContent,/about 16 GB of memory/);
  get("routingOn").checked=true;get("routingOn").onchange();
  assert.equal(get("deepmodel").disabled,false);
  assert.equal(get("saveRouting").disabled,true,"on without a deep model cannot be saved");
  get("deepmodel").value="qwen3.8:27b";get("deepmodel").onchange();
  assert.equal(get("saveRouting").disabled,false);
});
test("a confirmed save sends the routing choice; turning it off sends no deep model",async()=>{
  const {calls,get}=await page(new Map(),"#routing","routing-confirm");
  get("routingOn").checked=false;get("routingOn").onchange();
  assert.equal(get("saveRouting").disabled,false);
  get("saveRouting").click();await turn();
  const sent=calls.find(c=>c[0]==="routing");
  assert.ok(sent,"saved after confirmation");
  assert.equal(sent[2].deep,"");
  assert.equal(sent[2].confirmed,true);
});

test("iPhone End session quits once, then a resumed icon reconnects without resending",async()=>{
  const store=new Map();
  const p=await page(store,"","active",true);
  assert.equal(store.size,0);
  assert.match(p.get("continuing").textContent,/still active/);
  assert.ok(p.calls.every(([,key])=>key==="paired-iphone"));
  await p.get("finish").onclick();
  assert.equal(p.get("chat").hidden,true);
  assert.match(p.get("notice").textContent,/quitting/);
  assert.equal(p.get("reconnect").hidden,false);
  p.events.visibilitychange();
  await turn();
  assert.equal(p.get("chat").hidden,false);
  assert.equal(p.get("send").disabled,false);
  assert.deepEqual(p.calls.map(([action])=>action),["doctor","voice","finish","doctor","voice"]);
});

// ---- When Aida is stuck she asks for the user's view ----
const made=(p,text)=>p.created.map(x=>x[1]).filter(el=>el.textContent===text);
test("her question appears in the thread and one tap answers it",async()=>{
  const p=await page(new Map(),"#fixture","ask");
  await p.send();
  await turn();
  const chat=p.calls.find(x=>x[0]==="chat")[2];
  assert.equal(chat.ask,true);
  assert.equal(p.calls.filter(x=>x[0]==="ask-status").length,1);
  const log=p.get("messages").children;
  const card=log[log.length-1];
  assert.equal(card.className,"bubble ask");
  assert.equal(card["aria-label"],"Aida asks for your view");
  assert.match(card.children[1].textContent,/^I'm leaning toward: A/);
  assert.equal(made(p,"I agree").length,1);
  assert.equal(made(p,"Skip").length,1);
  made(p,"I agree")[0].click();
  await turn();await turn();
  const first=p.calls.find(x=>x[0]==="ask-answer")[2];
  assert.deepEqual([first.id,first.text],[1,"yes"]);
  assert.equal(made(p,"I agree.").length,1);
  assert.equal(p.get("thinking").hidden,true);
  // A bare yes got one follow-up, which can be left as a plain yes.
  assert.equal(made(p,"Take my yes as-is").length,1);
  made(p,"Take my yes as-is")[0].click();
  await turn();await turn();
  const second=p.calls.filter(x=>x[0]==="ask-answer")[1][2];
  assert.deepEqual([second.id,second.text,second.as_is],[2,"",true]);
  assert.equal(made(p,"Thank you. I've kept that as a view we reached together.").length,1);
});
test("a different view needs words, and a new message skips the question",async()=>{
  const p=await page(new Map(),"#fixture","ask");
  await p.send();
  await turn();
  const send=made(p,"Send my view")[0];
  assert.equal(send.hidden,true);
  made(p,"I see it differently")[0].click();
  assert.equal(send.hidden,false);
  send.click();
  await turn();
  assert.equal(p.get("notice").textContent,"Write your view first.");
  assert.equal(p.calls.some(x=>x[0]==="ask-answer"),false);
  await p.send();
  await turn();
  assert.equal(made(p,"Skipped.").length,1);
  assert.equal(p.calls.some(x=>x[0]==="ask-answer"),false);
});
test("no question, no extra requests; the phone never asks for one",async()=>{
  const quiet=await page(new Map(),"#fixture");
  await quiet.send();
  await turn();
  assert.equal(quiet.calls.some(x=>x[0]==="ask-status"),false);
  const phone=await page(new Map(),"#fixture","ask",true);
  await phone.send();
  await turn();
  assert.equal(phone.calls.find(x=>x[0]==="chat")[2].ask,false);
  assert.equal(phone.calls.some(x=>x[0]==="ask-status"),false);
});
test("a reload picks an open question back up",async()=>{
  const p=await page(new Map(),"#fixture","ask-reload");
  await turn();
  assert.equal(p.calls.filter(x=>x[0]==="ask-status").length,1);
  const log=p.get("messages").children;
  assert.equal(log[log.length-1].className,"bubble ask");
});

"use strict";
const fs=require("fs");
const S=require("../web/scenarios.js");
const MAX_LINE=65536, MAX_FILE=2*1024*1024;
const VERSIONS=["2025-11-25","2025-06-18","2025-03-26","2024-11-05"];
const hasOwn=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
const sid=id=>(typeof id==="string"||typeof id==="number"||id===null)?id:null;
const NUM_FIELDS=[["wet","wetKg"],["fuel","fuelKg"],["carried","carriedKg"],["days","days"],["dv","dvKms"],["supplies","suppliesKg"],["delivery","deliveryKg"],["equipment","equipmentKg"]];
const TOOLS=[
 {name:"atlas_summary",description:"Read-only scenario summary. Returns route, ship and site counts plus the scenario digest.",inputSchema:{type:"object",properties:{},additionalProperties:false},annotations:{readOnlyHint:true}},
 {name:"atlas_compare",description:"Read-only single-route comparison with optional what-if cargo override.",inputSchema:{type:"object",properties:{routeIndex:{type:"integer",minimum:0},cargoKg:{type:"number",minimum:0,maximum:1000000}},required:["routeIndex"],additionalProperties:false},annotations:{readOnlyHint:true}}
];

function label(p,i){
 let s="";
 if(typeof p==="string")s=p;
 else if(p&&typeof p==="object")for(const k of ["type","kind","class","category","name","id","profile"])if(typeof p[k]==="string"){s=p[k];break;}
 if(s==="Human")return "Human";
 if(s==="Robot")return "Robot";
 if(s==="Probe")return "Probe";
 return "Custom "+(i+1);
}

function load(p){
 const st=fs.lstatSync(p);
 if(st.isSymbolicLink()||!st.isFile()||st.size>MAX_FILE)throw new Error();
 const fd=fs.openSync(p,fs.constants.O_RDONLY|(fs.constants.O_NOFOLLOW||0));
 try{const st2=fs.fstatSync(fd);if(!st2.isFile()||st2.size>MAX_FILE)throw new Error();return fs.readFileSync(fd,"utf8");}finally{fs.closeSync(fd);}
}

async function main(){
 const p=process.argv[2];
 if(typeof p!=="string"||!p)process.exit(1);
 let text;
 try{text=load(p);}catch{process.exit(1);}
 let parsed;
 try{parsed=await S.unpack(text);}catch{process.exit(1);}
 const plan=parsed&&parsed.plan;
 if(!plan||typeof plan!=="object"||!Array.isArray(plan.routes)||!Array.isArray(plan.sites)||!Array.isArray(plan.ships))process.exit(1);
 const profiles=parsed.profiles;
 if(!profiles||typeof profiles!=="object"||Array.isArray(profiles))process.exit(1);
 await serve(plan,profiles,parsed.hash);
}

async function serve(plan,profiles,hash){
 const R=plan.routes,SITES=plan.sites,PROFILES=profiles;
 const summary={routeCount:R.length,shipCount:plan.ships.length,siteCount:SITES.length,digest:typeof hash==="string"?hash:""};

 const write=async obj=>{
  const s=JSON.stringify(obj)+"\n";
  if(!process.stdout.write(s))await new Promise(resolve=>process.stdout.once("drain",resolve));
 };
 const err=(id,code,message)=>({jsonrpc:"2.0",id:sid(id),error:{code,message}});
 function respond(id,data,isError){const result={content:[{type:"text",text:JSON.stringify(data)}]};if(isError)result.isError=true;return{jsonrpc:"2.0",id:sid(id),result};}
 const invalid=id=>respond(id,{error:"invalid input"},true);

 async function handle(msg){
  if(!msg||typeof msg!=="object"||Array.isArray(msg)||msg.jsonrpc!=="2.0"||typeof msg.method!=="string"){
   if(msg&&typeof msg==="object"&&!Array.isArray(msg)&&hasOwn(msg,"id"))await write(err(msg.id,-32600,"Invalid Request"));
   return;
  }
  const method=msg.method;
  if(!hasOwn(msg,"id"))return;
  const id=msg.id;
  if(method==="initialize"){
   const requested=msg.params&&msg.params.protocolVersion;
   const version=VERSIONS.includes(requested)?requested:VERSIONS[0];
   await write({jsonrpc:"2.0",id:sid(id),result:{protocolVersion:version,capabilities:{tools:{listChanged:false}},serverInfo:{name:"atlas-mcp",version:"1.0.0"}}});
   return;
  }
  if(method==="ping"){await write({jsonrpc:"2.0",id:sid(id),result:{}});return;}
  if(method==="tools/list"){await write({jsonrpc:"2.0",id:sid(id),result:{tools:TOOLS}});return;}
  if(method!=="tools/call"){await write(err(id,-32601,"Method not found"));return;}
  const params=msg.params;
  if(!params||typeof params!=="object"||Array.isArray(params)||typeof params.name!=="string"){await write(invalid(id));return;}
  const args=params.arguments===undefined?{}:params.arguments;
  if(!args||typeof args!=="object"||Array.isArray(args)){await write(invalid(id));return;}
  if(params.name==="atlas_summary"){
   if(Object.keys(args).length!==0){await write(invalid(id));return;}
   await write(respond(id,summary));return;
  }
  if(params.name!=="atlas_compare"){await write(invalid(id));return;}
  const keys=Object.keys(args);
  for(const k of keys)if(k!=="routeIndex"&&k!=="cargoKg"){await write(invalid(id));return;}
  const ri=args.routeIndex;
  if(typeof ri!=="number"||!Number.isInteger(ri)||ri<0||ri>=R.length){await write(invalid(id));return;}
  let cargo;
  if(hasOwn(args,"cargoKg")){
   cargo=args.cargoKg;
   if(typeof cargo!=="number"||!Number.isFinite(cargo)||cargo<0||cargo>1000000){await write(invalid(id));return;}
  }
  const base=R[ri];
  const bundle=cargo===undefined?Object.assign({},base):Object.assign({},base,{cargo});
  let rows;
  try{rows=S.compare(bundle,SITES,PROFILES);}catch{await write(invalid(id));return;}
  if(!Array.isArray(rows)){await write(invalid(id));return;}
  const comparison=[];
  for(let i=0;i<rows.length;i++){
   const row=rows[i];
   if(!row||typeof row!=="object"||Array.isArray(row)){await write(invalid(id));return;}
   const out={profile:label(row.profile,i)};
   for(const [src,dst] of NUM_FIELDS){
    const v=row[src];
    if(typeof v!=="number"||!Number.isFinite(v)){await write(invalid(id));return;}
    out[dst]=v;
   }
   comparison.push(out);
  }
  const assumptions={transfer:bundle.mode==="Manual"?"Manual time and delta-v":"Automatic circular coplanar estimate",cargo:hasOwn(args,"cargoKg")?"Override":"Saved route",mass:"Illustrative rocket-equation estimate in kg"};
  await write(respond(id,{routeIndex:ri,cargoKg:bundle.cargo,assumptions,comparison}));
 }

 let buf="",drop=false;
 process.stdin.setEncoding("utf8");
 const over=s=>s.length>MAX_LINE||Buffer.byteLength(s,"utf8")>MAX_LINE;
 for await (const chunk of process.stdin){
  buf+=Buffer.isBuffer(chunk)?chunk.toString("utf8"):String(chunk);
  let idx;
  while((idx=buf.indexOf("\n"))!==-1){
   const line=buf.slice(0,idx).replace(/\r$/,"");
   buf=buf.slice(idx+1);
   if(drop){drop=false;continue;}
   if(!line)continue;
   if(over(line))continue;
   let msg;
   try{msg=JSON.parse(line);}catch{continue;}
   await handle(msg);
  }
  if(drop||over(buf)){drop=true;buf="";}
 }
}

main().catch(()=>process.exit(1));

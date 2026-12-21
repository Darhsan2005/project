import React,{useState,useEffect} from 'react';
import {createRoot} from 'react-dom/client';
import {BarChart,Bar,XAxis,YAxis,Tooltip,Legend,ResponsiveContainer} from 'recharts';
import './style.css';
const get=()=>JSON.parse(sessionStorage.getItem('s')||'null');
async function api(path,body){
  const r=await fetch('https://military-asset-backend-v0p0.onrender.com/api/'+path,{method:body?'POST':'GET',headers:{'Content-Type':'application/json',Authorization:'Bearer '+(get()?.token||'')},body:body&&JSON.stringify(body)});
  const d=await r.json().catch(()=>({error:'Server unreachable'}));
  if(r.status===401&&get()){sessionStorage.clear();location.reload()}
  if(!r.ok)throw Error(d.error);return d;
}
const label=s=>s.replace(/_id$/,'').replace(/_/g,' ').replace(/^./,c=>c.toUpperCase());
function useLoad(path,v){
  const[s,set]=useState({loading:true});
  useEffect(()=>{let on=true;set({loading:true});api(path).then(data=>on&&set({data}),e=>on&&set({error:e.message}));return()=>{on=false}},[path,v]);
  return s;
}
const State=({s})=>s.loading?<p role="status">Loading…</p>:s.error?<p className="bad" role="alert">{s.error}</p>:null;
function Field({name,value,set,options,type='text',any}){
  return <label>{label(name)}{options
    ?<select value={value||''} onChange={e=>set(e.target.value)}><option value="">{any||'Choose'}</option>{options.map(o=><option key={o.id} value={o.id}>{o.name}</option>)}</select>
    :<input type={type} min={type==='number'?1:undefined} value={value||''} onChange={e=>set(e.target.value)}/>}</label>;
}
function Table({rows,cols,action}){
  const[find,setFind]=useState('');
  const shown=rows.filter(r=>JSON.stringify(r).toLowerCase().includes(find.toLowerCase()));
  return <><input className="search" placeholder="Search" aria-label="Search" value={find} onChange={e=>setFind(e.target.value)}/>
  <div className="scroll"><table><thead><tr>{cols.map(c=><th key={c}>{label(c)}</th>)}{action&&<th/>}</tr></thead>
  <tbody>{shown.map(r=><tr key={r.id||r.equipment}>{cols.map(c=><td key={c}>{typeof r[c]==='object'?JSON.stringify(r[c]):r[c]}</td>)}{action&&<td>{action(r)}</td>}</tr>)}</tbody></table></div>
  {!shown.length&&<p>No records match.</p>}</>;
}
function Filters({f,setF,bases,equipment,user}){
  const p=k=>({name:k,value:f[k],set:v=>setF({...f,[k]:v})});
  return <div className="bar"><Field {...p('from')} type="date"/><Field {...p('to')} type="date"/>
    {user.role==='ADMIN'&&<Field {...p('base_id')} options={bases} any="All bases"/>}
    <Field {...p('equipment_id')} options={equipment} any="All equipment"/></div>;
}
const query=f=>new URLSearchParams(Object.entries(f).filter(x=>x[1])).toString();
function Dashboard(p){
  const[f,setF]=useState({}),[open,setOpen]=useState(false),s=useLoad('dashboard?'+query(f)),d=s.data;
  return <><Filters {...p} f={f} setF={setF}/><State s={s}/>{d&&<>
    <div className="cards">{[['opening','Opening balance'],['closing','Closing balance'],['net_movement','Net movement'],['purchases','Total purchases'],['transfer_in','Transfer in'],['transfer_out','Transfer out'],['assigned','Assigned assets'],['expended','Expended assets']].map(([k,n])=>
      k==='net_movement'?<button key={k} className="card" onClick={()=>setOpen(true)}>{n} (details)<b>{d[k]}</b></button>:<div key={k} className="card">{n}<b>{d[k]}</b></div>)}</div>
    <ResponsiveContainer height={280}><BarChart data={d.by_equipment}><XAxis dataKey="equipment"/><YAxis/><Tooltip/><Legend/><Bar dataKey="opening" name="Opening" fill="#8a9bb8"/><Bar dataKey="closing" name="Closing" fill="#14315c"/></BarChart></ResponsiveContainer>
    <Table rows={d.by_equipment} cols={['equipment','opening','purchases','transfer_in','transfer_out','expended','closing']}/>
    {open&&<div className="shade" onClick={()=>setOpen(false)}><div className="modal" role="dialog" aria-label="Net movement" onClick={e=>e.stopPropagation()}><h2>Net movement</h2>
      <p>Total purchases: {d.purchases}</p><p>Total transfer in: {d.transfer_in}</p><p>Total transfer out: {d.transfer_out}</p>
      <p><b>{d.purchases} + {d.transfer_in} − {d.transfer_out} = {d.net_movement}</b></p><button autoFocus onClick={()=>setOpen(false)}>Close</button></div></div>}
  </>}</>;
}
function Form({title,path,fields,lists,done,init={}}){
  const[v,setV]=useState(init),[msg,setMsg]=useState(),[busy,setBusy]=useState(false);
  async function send(e){e.preventDefault();setBusy(true);
    const body=Object.fromEntries(Object.entries(v).map(([k,x])=>[k,/quantity|_id$/.test(k)&&k!=='personnel_id'?Number(x):x]));
    try{await api(path,body);setV(init);setMsg({ok:'Saved'});done()}catch(e){setMsg({bad:e.message})}setBusy(false)}
  return <form onSubmit={send}><h2>{title}</h2><div className="bar">{fields.map(k=><Field key={k} name={k} value={v[k]} set={x=>setV({...v,[k]:x})} options={lists[k]} type={k==='date'?'date':k==='quantity'?'number':k==='password'?'password':'text'}/>)}
    <button disabled={busy}>{busy?'Saving…':'Save'}</button></div>{msg&&<p role="status" className={msg.ok?'ok':'bad'}>{msg.ok||msg.bad}</p>}</form>;
}
function Records(p){
  const{path,cols,fields,title,write}=p,[f,setF]=useState({}),[n,setN]=useState(0),s=useLoad(path+'?'+query(f),n),[sel,setSel]=useState();
  const done=()=>setN(x=>x+1),lists={base_id:p.bases,from_base_id:p.bases,to_base_id:p.bases,equipment_id:p.equipment};
  const rows=s.data?.map(r=>path==='transfers'&&p.user.base_id?{...r,direction:r.to_base_id===p.user.base_id?'Incoming':'Outgoing'}:r);
  return <>{write&&<Form title={title} path={path} fields={fields} lists={lists} done={done}/>}
    {sel&&<div className="panel"><p>Assignment {sel.id}: {sel.personnel_name}, {sel.equipment}</p>
      <Form title="Record return" path={`assignments/${sel.id}/return`} fields={['quantity']} lists={{}} done={done}/>
      <Form title="Record expenditure" path="expenditures" init={{assignment_id:sel.id}} fields={['quantity','date','reason']} lists={{}} done={done}/>
      <button onClick={()=>setSel()}>Close</button></div>}
    <h2>History</h2><Filters {...p} f={f} setF={setF}/><State s={s}/>
    {rows&&<Table rows={rows} cols={path==='transfers'&&p.user.base_id?['direction',...cols]:cols} action={path==='assignments'&&(r=><button onClick={()=>setSel(r)}>Update</button>)}/>}</>;
}
function Admin({bases}){
  const[n,setN]=useState(0),u=useLoad('users',n),a=useLoad('audit',n),done=()=>setN(x=>x+1);
  return <><Form title="Add user" path="users" fields={['username','password','role','base_id']} lists={{role:['ADMIN','COMMANDER','LOGISTICS'].map(x=>({id:x,name:x})),base_id:bases}} done={done}/>
    <Form title="Add base (reload to use it)" path="bases" fields={['name']} lists={{}} done={done}/><Form title="Add equipment (reload to use it)" path="equipment" fields={['name']} lists={{}} done={done}/>
    <h2>Users</h2><State s={u}/>{u.data&&<Table rows={u.data} cols={['username','role','base_id']}/>}
    <h2>Audit log</h2><State s={a}/>{a.data&&<Table rows={a.data} cols={['created_at','user_id','role','action','type','previous_values','updated_values']}/>}</>;
}
const P=['base_id','equipment_id','quantity','date'];
const PAGES={
  Dashboard:{},
  Purchases:{path:'purchases',title:'Add purchase',fields:[...P,'reference'],cols:['date','base','equipment','quantity','reference'],write:['ADMIN','LOGISTICS']},
  Transfers:{path:'transfers',title:'New transfer',fields:['from_base_id','to_base_id','equipment_id','quantity','date','reference'],cols:['date','from_base','to_base','equipment','quantity','reference'],write:['ADMIN','LOGISTICS']},
  Assignments:{path:'assignments',title:'Assign assets',fields:[...P,'personnel_id','personnel_name'],cols:['date','base','equipment','personnel_id','personnel_name','quantity','returned','expended'],write:['ADMIN','COMMANDER'],see:['ADMIN','COMMANDER']},
  Expenditures:{path:'expenditures',title:'Record expenditure from unassigned stock',fields:[...P,'reason'],cols:['date','base','equipment','quantity','reason','assignment_id'],write:['ADMIN','COMMANDER'],see:['ADMIN','COMMANDER']},
  Administration:{see:['ADMIN']}};
function Shell({user}){
  const[page,setPage]=useState('Dashboard'),b=useLoad('bases',page),e=useLoad('equipment',page),c=PAGES[page];
  const shared={user,bases:b.data||[],equipment:e.data||[]};
  async function out(){await api('logout',{}).catch(()=>{});sessionStorage.clear();location.reload()}
  return <div className="shell"><nav><strong>Asset Ledger</strong>{Object.entries(PAGES).filter(([,x])=>!x.see||x.see.includes(user.role)).map(([n])=><button key={n} className={n===page?'on':''} onClick={()=>setPage(n)}>{n}</button>)}
    <span>{user.username} ({user.role.toLowerCase()})</span><button onClick={out}>Sign out</button></nav>
    <main><h1>{page}</h1>{page==='Dashboard'?<Dashboard {...shared}/>:page==='Administration'?<Admin {...shared}/>:<Records key={page} {...shared} {...c} write={c.write.includes(user.role)}/>}</main></div>;
}
function Login(){
  const[v,set]=useState({}),[err,setErr]=useState();
  async function go(e){e.preventDefault();try{sessionStorage.setItem('s',JSON.stringify(await api('login',v)));location.reload()}catch(x){setErr(x.message)}}
  return <form className="login" onSubmit={go}><h1>Asset Ledger</h1>{['username','password'].map(k=><Field key={k} name={k} type={k==='password'?k:'text'} value={v[k]} set={x=>set({...v,[k]:x})}/>)}<button>Sign in</button>{err&&<p className="bad" role="alert">{err}</p>}</form>;
}
createRoot(document.getElementById('root')).render(get()?<Shell user={get().user}/>:<Login/>);

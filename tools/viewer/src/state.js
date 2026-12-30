// One owner of the position and of the lifetime of every part of the screen (NovaUI convention: the root owns the state).
// createViewerState({model,revision,live}) is the same transition for offline and live. It has no DOM and no network: the
// host delivers the answers and draws from the snapshot it is given. Nothing here walks the journal on a tail delivery:
// an accepted append pushes the tail onto the end of the same array, and the graph, the list, the scale and the details
// read one position.
// A revision is 64 hex digits of the journal, or '' for offline and archive. The model of a tree has no history or
// history null; the model null means the binding to the instance is lost.
// Messages to receive(msg, run):
//   {kind:'full', model, revision}                  the whole projection
//   {kind:'unchanged', revision}                    the journal still stands at `revision`
//   {kind:'append', base, revision, count, model}   the whole projection whose history.events is the tail after `base`;
//                                                    `count` is the length of the whole journal; the tail may be empty
//   {kind:'reset', base:'', revision, count, model} the whole projection after a replacement or a late reader
// An append is accepted only from a non-empty `base` equal to the open revision, when the trace, the contract and the
// artifact are those of the open run and `count` is the open length plus the tail. Anything else is refused as 'resync':
// the host waits for the reset of the server. A whole projection of the same run keeps the position while the open lines
// stand or only grow; a changed prefix is another run.
// The answer of receive names the outcome of the message: opened, appended, unchanged, resync (wait for the reset),
// reject (not a delivery), cleared (the model is null), stale (another run than the one asked about), destroyed.
// In the page the file declares createViewerState itself: embed it once, do not declare that name again.
const viewerState=(()=>{
// null is a value a model carries (history null, a lost model): it reads as no fields, never as a crash.
const obj=v=>v!==null&&typeof v==='object'?v:{}
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b)
const hex=/^[0-9a-f]{64}$/
const revisionOf=r=>typeof r==='string'&&(r===''||hex.test(r))
// The lines of a model: none for a tree, null when the field is there and is not a list.
const linesOf=m=>{const e=obj(obj(m).history).events;return e===undefined||e===null?[]:Array.isArray(e)?e:null}
// The journal of a run. Compared as they are, so a string never passes through obj().
const journal=m=>{const h=obj(obj(m).history);return [h.trace,h.contract,h.artifact]}
// The whole binding of a run: the journal, the machine, its versions and the pinned migration report.
const binding=m=>{const whole=obj(m);return [...journal(m),obj(whole.meta),whole.versions,obj(obj(whole.migration)).report_sha256]}
// -1: the open lines changed or became fewer; 0: the same; 1: the same and more after them.
function prefix(before,after){
 if(after.length<before.length)return -1
 for(let i=0;i<before.length;i++)if(!same(before[i],after[i]))return -1
 return after.length>before.length?1:0
}

function createViewerState(options){
 const o=obj(options)
 const live=o.live===true
 const listeners=new Set()
 let model=null,events=[],cursor=-1,follow=true,selection=null,local={},link='idle',run=0,head='',prev=null,destroyed=false
 const out=()=>({live,link,run,revision:head,model,events,cursor,follow,selection,local})
 const emit=(kind,extra={})=>{const s=out();for(const l of [...listeners])l(s,{kind,run,...extra});return s}
 // The cursor stays inside the journal while paused; following is the last event, or none before the first one.
 const place=()=>{cursor=events.length?(follow?events.length-1:Math.min(Math.max(cursor,0),events.length-1)):-1}
 const resync=()=>{if(link!=='resync'){link='resync';emit('resync')}return 'resync'}
 // The answer names the outcome of the message alone. Any accepted answer that stands after a broken or unproven
 // link announces the link once; an accepted answer with the link already proven announces nothing about it.
 const arrive=()=>{if(link!=='ok'){link='ok';emit('link')}}
 const restart=()=>{run++;follow=true;cursor=-1;selection=null;local={}}

 // A whole projection. The position, the choice and the local view stand while the open lines stand or only grow;
 // another binding, or the same trace over other lines, is another run.
 function open(next,revision,guard){
  if(destroyed)return 'destroyed'
  if(guard!==undefined&&guard!==run)return 'stale'
  if(next===null||next===undefined)return clear()
  if(typeof next!=='object'||!revisionOf(revision))return 'reject'
  const all=linesOf(next)
  if(!all)return 'reject'
  const kept=!!model&&same(binding(next),binding(model))
  // The open revision over the open length confirms the journal that is already read: no walk over the lines.
  const lines=kept?(revision!==''&&revision===head&&all.length===events.length?0:prefix(events,all)):-1
  const stood=lines>=0,attach=lines===0
  if(!stood)restart()
  // A tree has no journal to join: its projection is kept as delivered, without a history of its own.
  events=attach?events:all.slice()
  model=next.history==null?next:{...next,history:{...next.history,events}}
  head=revision
  prev=null
  place()
  arrive()
  emit('full',{changed:!stood,joined:attach})
  return 'opened'
 }
 function append(m,guard){
  if(destroyed)return 'destroyed'
  if(guard!==undefined&&guard!==run)return 'stale'
  const tail=linesOf(m.model)
  if(tail===null||typeof m.revision!=='string'||!hex.test(m.revision)||!Number.isSafeInteger(m.count)||m.count<0)return 'reject'
  // An empty base continues nothing.
  if(!model||typeof m.base!=='string'||m.base==='')return resync()
  if(!Array.isArray(m.model?.history?.events)||!same(binding(m.model),binding(model)))return resync()
  // The same answer twice is nothing new, not a reason to read the whole journal again.
  if(m.base===prev&&m.revision===head)return 'unchanged'
  if(m.base!==head||m.base===m.revision)return resync()
  if(m.count!==events.length+tail.length)return resync()
  for(const e of tail)events.push(e)
  model={...m.model,history:{...obj(m.model.history),events}}
  prev=m.base;head=m.revision
  place()
  arrive()
  emit('append',{added:tail.length})
  return 'appended'
 }
 function whole(m,guard){
  if(destroyed)return 'destroyed'
  if(m.base!=='')return 'reject'
  if(!revisionOf(m.revision)||!Number.isSafeInteger(m.count)||m.count<0)return 'reject'
  if(m.model!==null&&(typeof m.model!=='object'||(linesOf(m.model)||[]).length!==m.count))return resync()
  return open(m.model,m.revision,guard)
 }
 function receive(message,guard){
  const m=obj(message)
  switch(m.kind){
   // A lost model is null; a full answer without the field is not a delivery and clears nothing.
   case 'full':return m.model===undefined?'reject':open(m.model,m.revision,guard)
   case 'append':return append(m,guard)
   case 'reset':return whole(m,guard)
   case 'unchanged':{
    if(destroyed)return 'destroyed'
    if(guard!==undefined&&guard!==run)return 'stale'
    if(!model||!revisionOf(m.revision)||m.revision!==head)return resync()
    // An unchanged status is not declared a second time.
    arrive()
    return 'unchanged'
   }
   default:return 'reject'
  }
 }
 function clear(){
  run++;model=null;events=[];cursor=-1;follow=true;selection=null;local={};head='';prev=null
  emit('clear')
  return 'cleared'
 }
 const ready=()=>!destroyed&&!!events.length
 function seek(i){
  if(!ready()||!Number.isSafeInteger(i))return false
  follow=false;selection=null
  cursor=Math.min(Math.max(i,0),events.length-1)
  emit('cursor')
  return true
 }
 function setFollow(value){
  if(destroyed)return false
  const next=value===true
  if(next===follow)return false
  follow=next;place()
  emit('follow')
  return true
 }
 function select(item){
  if(destroyed)return false
  const next=item&&typeof item==='object'?item:null
  if(same(next,selection))return false
  selection=next
  emit('select')
  return true
 }
 // The view of this run alone (scale, offset, scroll): it survives a tail and ends with the run.
 function setLocal(name,value){
  if(destroyed)return false
  const patch=typeof name==='object'?obj(name):{[name]:value}
  const next={...local,...patch}
  if(same(next,local))return false
  local=next
  emit('local')
  return true
 }
 function disconnect(){
  if(destroyed||link==='lost')return false
  link='lost'
  emit('link')
  return true
 }
 function subscribe(listener){
  if(destroyed||typeof listener!=='function')return ()=>false
  listeners.add(listener)
  return ()=>listeners.delete(listener)
 }
 function destroy(){
  if(destroyed)return false
  emit('destroy')
  destroyed=true
  listeners.clear()
  model=null;events=[];cursor=-1;selection=null;local={};head='';prev=null
  return true
 }
 const state={live,snapshot:out,subscribe,receive,open,clear,seek,follow:setFollow,select,setLocal,disconnect,destroy,
  get revision(){return head},get run(){return run}}
 // Nothing is opened when no model was given: the screen stays empty until the first delivery. The first page
 // proves no link, so the position stays idle until the host delivers an answer. Without a revision it is an archive.
 if(o.model!==undefined){open(o.model,o.revision===undefined?'':o.revision);link='idle'}
 return state
}
return {createViewerState}
})()
const {createViewerState}=viewerState
export {createViewerState}

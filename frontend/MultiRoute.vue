<script setup lang="ts">
import {computed, ref, watch} from 'vue'
import {suggestOrder,type Coordinate} from './routeOrder'
import {ArrowUp, ArrowDown, Route, X} from 'lucide-vue-next'

type Stop = { city:string; days:number; transport:string }
const props=defineProps<{
  form:{ origin:string; return_to:string; stops:Stop[]; days:number }
  sideTrips?:string[]
}>()
const modes=['智能推荐','高铁','火车','自驾','大巴','飞机']
const total=computed(()=>props.form.stops.reduce((sum,stop)=>sum+stop.days,0))
const feedback=ref('')

const signature=computed(()=>JSON.stringify([props.form.origin,props.form.return_to,props.form.stops]))
const pending=ref(false)
const suggestion=ref<ReturnType<typeof suggestOrder>>()
let controller:AbortController|undefined
watch(signature,(_,__,cleanup)=>{
  suggestion.value=undefined
  const revision=new AbortController()
  controller=revision
  pending.value=false
  cleanup(()=>revision.abort())
},{immediate:true})
async function compareOrder(){
  const {origin,return_to,stops}=props.form
  const names=stops.map(s=>s.city)
  const signal=controller!.signal
  pending.value=true
  feedback.value=''
  try {
    const points=new Map<string,Coordinate>()
    const queue=[...new Set([origin,...names,return_to].filter(Boolean))]
    async function locate(){
      while(queue.length && !signal.aborted){
        const city=queue.shift()!
        const response=await fetch('/api/destination?q='+encodeURIComponent(city),{signal})
        if(!response.ok) throw new Error()
        const point:Coordinate=await response.json()
        if(!Number.isFinite(point.latitude)||!Number.isFinite(point.longitude)) throw new Error()
        points.set(city,point)
      }
    }
    await Promise.all([locate(),locate()])
    if(signal.aborted) return
    const result=suggestOrder(names,points,origin,return_to)
    if(result.saved) suggestion.value=result
    else feedback.value='按城市间直线距离比较，建议保持当前顺序。'
  } catch {
    if(!signal.aborted) feedback.value='部分城市暂时无法定位，保留原顺序。'
  } finally { if(!signal.aborted) pending.value=false }
}
function applyOrder(){
  if(!suggestion.value) return
  const stops=props.form.stops
  const next=suggestion.value.order.map(name=>stops.find(s=>s.city===name)!)
  props.form.stops=next.map((s,i)=>({...s,transport:stops[stops.indexOf(s)-1]===next[i-1]?s.transport:'智能推荐'}))
  feedback.value='已按建议排序，变更路段将重新推荐交通。'
}

function setDays(stop:Stop, event:Event){
  const days=Number((event.target as HTMLSelectElement).value)
  if(!Number.isInteger(days) || days<1 || total.value-stop.days+days>15) return
  stop.days=days
  props.form.days=total.value
  feedback.value=''
}

function reorder(index:number, delta:-1|0|1){
  const {stops}=props.form
  const next=index+delta
  if(next<0 || next>=stops.length || (!delta && stops.length<=2)) return
  const previous=stops.slice()
  const [stop]=stops.splice(index,1)
  if(delta) stops.splice(next,0,stop)
  // A travel mode belongs to a specific pair of cities, not just the arrival city.
  let reset=false
  stops.forEach((item,i)=>{
    if(previous[previous.indexOf(item)-1]!==stops[i-1] && item.transport!=='智能推荐'){
      item.transport='智能推荐'
      reset=true
    }
  })
  props.form.days=total.value
  feedback.value=(delta ? stop.city+'已移到第 '+(next+1)+' 站。' : '已移除'+stop.city+'及其 '+stop.days+' 天。')
    +(reset?'变更路段的交通已恢复智能推荐。':'')
}
</script>

<template>
  <section class="multi-route" aria-label="多城路线">
    <header>
      <h2><Route/>多城路线</h2>
      <span aria-live="polite">{{form.stops.length}} 站 · 共 {{total}} 天</span>
    </header>
    <div class="fields">
      <label>出发地<input v-model.trim="form.origin" maxlength="100" placeholder="选填"></label>
      <label>返程目的地<input v-model.trim="form.return_to" maxlength="100" placeholder="选填"></label>
    </div>
    <small>只在下方城市安排游览，每站天数含途中时间。</small>
    <ol>
      <li v-for="(stop,i) in form.stops" :key="stop.city">
        <div class="city-row">
          <span class="sequence">{{i+1}}</span>
          <strong>{{stop.city}}</strong>
          <span v-if="sideTrips?.includes(stop.city)" class="detour">顺游</span>
          <button type="button" :aria-label="'上移'+stop.city" :disabled="!i" @click="reorder(i,-1)"><ArrowUp/></button>
          <button type="button" :aria-label="'下移'+stop.city" :disabled="i===form.stops.length-1" @click="reorder(i,1)"><ArrowDown/></button>
          <button v-if="form.stops.length>2" type="button" :aria-label="'移除'+stop.city" @click="reorder(i,0)"><X/></button>
        </div>
        <div class="fields">
          <label>停留天数
            <select :value="stop.days" :aria-label="stop.city+'停留天数'" @change="setDays(stop,$event)">
              <option v-for="n in Math.max(1,15-total+stop.days)" :key="n" :value="n">{{n}} 天</option>
            </select>
          </label>
          <label v-if="i">从{{form.stops[i-1].city}}出发
            <select v-model="stop.transport" :aria-label="form.stops[i-1].city+'到'+stop.city+'的交通方式'">
              <option v-for="mode in modes" :key="mode">{{mode}}</option>
            </select>
          </label>
        </div>
      </li>
    </ol>
    <template v-if="form.stops.length>2 || form.origin || form.return_to">
      <button v-if="!suggestion" type="button" class="order" :disabled="pending" @click="compareOrder">{{pending?'正在比较距离…':'看看更顺路的顺序'}}</button>
      <div v-else>
        <strong>{{suggestion.order.join(' → ')}}</strong>
        <small>城市间直线距离合计约少 {{suggestion.saved}} 公里，实际用时取决于交通。</small>
        <button type="button" class="order" @click="applyOrder">采用这个顺序</button>
      </div>
    </template>
    <small v-if="total>=15">最多安排 15 天，可先减少其他城市的停留天数。</small>
    <small role="status">{{feedback}}</small>
  </section>
</template>

<style scoped>
.multi-route { margin:18px 0; padding:16px 20px; border-radius:18px; background:#fffefaab; border:1px solid #24494324 }
header,.city-row { display:flex; align-items:center; color:var(--teal) }
header { justify-content:space-between; font-size:.875rem }
h2 { font-size:1.22rem; display:flex; align-items:center; gap:8px }
h2 svg { color:var(--accent); width:21px; height:21px }
ol { margin:12px 0 0; list-style:none; padding:0 }
li { border-top:1px solid var(--line); padding:8px 0 }
.sequence { flex:none; border-radius:50%; width:24px; height:24px; background:var(--teal); color:white; text-align:center; line-height:24px; font-size:.8125rem; margin-right:8px }
.detour { flex:none; color:var(--accent); font-size:.8125rem; margin-left:6px }
strong,label { overflow-wrap:anywhere }
button { width:44px; flex:none; border-radius:10px }
button:first-of-type { margin-left:auto }
button.order { width:auto; color:var(--teal); padding:0 14px; background:var(--fog) }
button:disabled { opacity:.3 }
button:enabled:hover { background:#2449430c }
.fields { align-items:end }
.fields select:focus-visible { outline:2px solid var(--accent); outline-offset:3px }
small { margin-top:6px }
small:empty { margin:0 }
@media(min-width:1160px) {
  li { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,1.15fr); align-items:center; gap:20px }
  li .fields { grid-template-columns:minmax(0,.85fr) minmax(0,1.15fr) }
}
@media(max-width:560px) {
  .multi-route { padding:12px }
  .fields select { padding-inline:7px }
}
</style>

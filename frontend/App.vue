<script setup lang="ts">
import {computed, onMounted, reactive, ref, nextTick, watch} from 'vue'
import {Mountain, Landmark, Utensils, Camera, Sunset, MoonStar, MapPin, Shuffle, ChevronDown} from 'lucide-vue-next'
import {Compass, ArrowRight, ArrowLeft, X, History, Plus, Lock, LockOpen, ChevronRight, Footprints, RefreshCcw, Check, ExternalLink} from 'lucide-vue-next'
import {recommend, cityFrom, advice, regionOf, regionalChoices} from './suggestions'
import MealStop from './MealStop.vue'
import TripOverview from './TripOverview.vue'
import JourneySky from './JourneySky.vue'
import {mapLink, dayMap} from './maps'
import {useCover, type City} from './useCover'

const choices = ['自然','文化','美食','摄影']
const themeIcons = [Mountain,Landmark,Utensils,Camera]
const examples = ['两个人周末去泉州，想逛古城、吃小吃','想去大理玩三天，看湖、骑行，慢一点','去青岛两天，想沿海拍照，预算 3000 元']
const example = ref(0)
const composer = ref<HTMLTextAreaElement>()
const modes=['待定','飞机','高铁','火车','自驾','大巴','当地出发']
const lodgings=['智能推荐','经济酒店','舒适酒店','民宿','青旅','度假酒店','已安排']
const initial = {destination:'',landscape:'',start:'',days:2,travelers:2,budget:null as number|null,
  stay:'智能推荐',rooms:1,nightly:null as number|null,fare:null as number|null,arrival:'待定',departure:'待定',mobility:'智能推荐',
  themes:[] as string[],pace:'适中',walk_limit:null as number|null,must:'',avoid:''}
const form=reactive({...initial,themes:[] as string[]})
type Step='start'|'discover'|'style'|'confirm'|'result'
const step=ref<Step>('start')
const choosing=ref(false)

const prompt=ref(''),message=ref(''),error=ref('')
const region=ref('')
type Match={name:string,label:string,area:string,exact:boolean}
const matches=ref<Match[]>([]), matchFilter=ref(''), matchedName=ref('')
const visibleMatches=computed(()=>matches.value.filter(m=>m.name.includes(matchFilter.value.trim())))
const ambiguous=computed(()=>matches.value.some(m=>m.exact))
const corrections=ref<Record<string,string[]>>({})
const baseName=computed(()=>plan.value?.city.level && plan.value.city.level!=='城市' ? plan.value.city.name : plan.value?.city.name.replace(/市$/,'')+'市区')
const suggestions=computed(()=>region.value ? regionalChoices(region.value) : recommend(prompt.value,form.themes))
const confirmRegion=computed(()=>regionOf(form.destination))
const intro=computed(()=>advice(form.destination,form.themes))
const today=new Date()
const minDate=[today.getFullYear(),String(today.getMonth()+1).padStart(2,'0'),String(today.getDate()).padStart(2,'0')].join('-')
const steps:Step[]=['start','discover','style','confirm','result']
const previousCity=ref('')
const placesCity=ref('')
const previousStep=ref<'style'|'confirm'>('style')
const checkPlaces=ref(false)
const hasPlaces=computed(()=>Boolean(form.must || form.avoid))
const hasWishes=computed(()=>hasPlaces.value || (form.walk_limit!=null && String(form.walk_limit)!==''))
const wishes=ref<HTMLDetailsElement>()
const openWishes=ref(false)
const transport=ref<HTMLDetailsElement>()
const screen=computed(()=>matches.value.length?'matches':step.value)
const returning=ref(false)
watch(screen,(next,previous)=>{
  if(next==='style') openWishes.value=Boolean(hasWishes.value || checkPlaces.value)
  if(previous!=='matches') returning.value=next!=='matches' && steps.indexOf(next)<steps.indexOf(previous)
})
function go(next:Step) {
  matches.value=[]
  matchFilter.value=''
  corrections.value={}
  step.value=next
  message.value=error.value=''
  retry.value=null
  nextTick(()=>{
    window.scrollTo(0,0)
    document.querySelector<HTMLElement>('main h1')?.focus({preventScroll:true})
  })
}
function back() {
  if(matches.value.length) {returning.value=true;matches.value=[];matchFilter.value='';return}
  if(step.value==='discover' && previousCity.value) {
    form.destination=previousCity.value
    previousCity.value=''
    go(previousStep.value)
    returning.value=true
    return
  }
  if(step.value==='style' && choosing.value && hasPlaces.value) placesCity.value=form.destination
  if(step.value==='style' && !choosing.value) go('start')
  else go(steps[steps.indexOf(step.value)-1])
}
function explore(area='') {
  if((step.value==='style'||step.value==='confirm') && !confirmRegion.value) {
    previousCity.value=form.destination
    previousStep.value=step.value
  }
  region.value=area
  choosing.value=true
  form.destination=''
  go('discover')
}
async function checkName(name:string) {
  if(matchedName.value===name) return true
  const options:Match[]=await api('matches?q='+encodeURIComponent(name))
  if(options.length===1 && options[0].exact) {
    form.destination=options[0].name
    matchedName.value=form.destination
    return true
  }
  if(!options.length) {matchedName.value=name;return true}
  matches.value=options
  matchFilter.value=''
  window.scrollTo(0,0)
  return false
}
function acceptName(name:string) {
  if(regionOf(name)) return explore(regionOf(name))
  form.destination=matchedName.value=name
  finishChoice()
}
function finishChoice() {
  const original=previousCity.value || placesCity.value
  const changed=original && original!==form.destination
  placesCity.value=''
  if(changed && hasPlaces.value) checkPlaces.value=true
  const next=previousCity.value ? previousStep.value : step.value==='confirm'?'confirm':'style'
  previousCity.value=''
  go(checkPlaces.value?'style':next)
}
function choose(city:string) {
  if(city.trim().length<2) return
  if(regionOf(city)) return explore(regionOf(city))
  form.destination=city.trim()
  action(async()=>{if(await checkName(form.destination)) finishChoice()})
}
function reviewMust() {
  if(checkPlaces.value) { if(wishes.value) wishes.value.open=true; return }
  if(!form.must.trim() || Object.keys(corrections.value).length) return go('confirm')
  action(async()=>{
    const names=[...new Set(list(form.must))].slice(0,15)
    const hints=await Promise.all(names.map(async name=>[name,await api('matches?landmark=true&q='+encodeURIComponent(name))]))
    corrections.value=Object.fromEntries(hints.filter(([,items])=>items.length))
    if(!Object.keys(corrections.value).length) go('confirm')
    else if(wishes.value) wishes.value.open=true
  })
}
function replaceMust(oldName:string, name:string) {
  form.must=list(form.must).map(v=>v===oldName?name:v).join('、')
  delete corrections.value[oldName]
}
const trip = ref<any>(null), plan = ref<any>(null), dayIndex = ref(0), history = ref<any[]>([])
const panel = ref<HTMLDialogElement>(), detail = ref<any>(null), drawer = ref('')
const locks = ref<string[]>([]), change = ref('下午换成室内活动，少走路')
const working = ref(false), jobId = ref(''), retry = ref<any>(null)
const activeDay = computed(()=>plan.value?.days[dayIndex.value])
const dayHeader = ref<HTMLElement>()
async function turnDay(index:number) {
  if(!plan.value?.days[index]) return
  dayIndex.value=index
  await nextTick()
  const header=dayHeader.value
  if(!header) return
  header.querySelector<HTMLElement>('select,button[aria-pressed="true"]')?.focus({preventScroll:true})
  header.scrollIntoView({block:'start',behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})
}
const evening = computed(()=>hotel.value?.evenings?.[dayIndex.value] ?? activeDay.value?.evening)
const sky = computed(()=>activeDay.value?.weather)
const preview = ref<City>()
const locating = ref(false)
const previewName = computed(()=>!matches.value.length && ['style','confirm'].includes(step.value)
  && !confirmRegion.value ? form.destination.trim() : '')
watch(previewName, async (name, _, cleanup)=>{
  preview.value=undefined
  locating.value=name.length>=2
  if (!locating.value) return
  const controller=new AbortController()
  cleanup(()=>controller.abort())
  try {
    const response=await fetch('/api/destination?q='+encodeURIComponent(name),{signal:controller.signal})
    if (!response.ok) return
    const city=await response.json()
    if (!controller.signal.aborted) preview.value=city
  } catch { /* Planning can continue without a preview. */ }
  finally { if (!controller.signal.aborted) locating.value=false }
})
const {photo:cover, loading:coverLoading} = useCover(
  computed(()=>step.value==='result' ? plan.value?.city : preview.value || (previewName.value ? {name:previewName.value} : undefined)),
  computed(()=>step.value==='result' ? activeDay.value?.date : form.start || minDate))
const stages = ['旅行偏好','出行信息']
const stage = computed(()=>steps.indexOf(step.value)-steps.indexOf('style'))
const stay = computed(()=>plan.value?.stay_plan)
const hotel = computed(()=>stay.value?.options[stay.value.selected])
const outing = computed(()=>activeDay.value?.outing)
const alternatives = computed(()=>(plan.value?.alternatives ?? plan.value?.city.excursions ?? []).filter((r:any)=>
  !plan.value.days.some((day:any)=>day.items.some((i:any)=>i.place.name===r.place.name))))
function addOuting(name:string) {
  form.must=[...new Set([...list(form.must),name])].join('、')
  go('confirm')
}
const dailyMap=computed(()=>activeDay.value && !plan.value.city.demo
  ? dayMap(activeDay.value,hotel.value,dayIndex.value,plan.value.days.length,trip.value.settings) : null)
const current = computed(()=>trip.value?.versions.find((v:any)=>v.id===trip.value.active))
const draft = computed(()=>plan.value && plan.value.id!==trip.value.active)
const canSave = computed(()=>draft.value && plan.value.base===trip.value.active)
const progress = ref('')
const clock = (minutes:number)=>String(Math.floor(minutes/60)).padStart(2,'0')+':'+String(minutes%60).padStart(2,'0')
const price = (range:number[]|null)=>range ? (range[1] ? '¥'+range.join(' – ') : '免费') : '待核实'
const list = (text:string)=>text.split(/[，,、；;\n]/).map(s=>s.trim()).filter(Boolean)
function toggle(array:string[], name:string) {
  const index = array.indexOf(name)
  if(index<0) array.push(name)
  else array.splice(index,1)
}
function setPreferences(input:{themes?:string[],landscape?:string}) {
  form.themes=choices.filter(tag=>input.themes?.includes(tag))
  form.landscape=form.themes.includes('自然') ? input.landscape || '' : ''
}
function toggleTheme(tag:string) {
  toggle(form.themes,tag)
  if(!form.themes.includes('自然')) form.landscape=''
}
function show(name:string, item?:any) {
  drawer.value=name
  detail.value=item
  panel.value?.showModal()
}
async function api(path:string, data?:any, method=data===undefined?'GET':'POST') {
  const response=await fetch('/api/'+path,data===undefined?{method}:{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)})
  const value=await response.json()
  if(!response.ok) throw new Error(typeof value.detail==='string'?value.detail:'请检查出行条件，人数、天数和预算需在范围内。')
  return value
}
async function action(fn:()=>Promise<void>) {
  if(working.value) return
  working.value=true
  error.value=message.value=progress.value=''
  retry.value=null
  try {await fn()}
  catch(e:any) {error.value=e.message==='Failed to fetch'?'服务连接中断，请检查本地服务后重试。':e.message}
  finally {working.value=false;jobId.value=''}
}
async function parse(undecided=false) {
  previousCity.value=''
  placesCity.value=''
  checkPlaces.value=false
  if(!prompt.value.trim()) {
    if(undecided) {
      Object.assign(form,initial,{themes:[]})
      explore()
    }
    return
  }
  await action(async()=>{
    progress.value='正在整理你的想法'
    const result=await api('intake',{text:prompt.value,destination:''})
    Object.assign(form,initial,{themes:[]},result.fields)
    setPreferences(result.fields)
    form.rooms=Math.ceil(form.travelers/2)
    if(undecided) return explore()
    form.destination=cityFrom(prompt.value,result.fields.destination)
    region.value=regionOf(form.destination)
    if(region.value) return explore(region.value)
    choosing.value=!form.destination
    if(!choosing.value && !await checkName(form.destination)) return
    go(choosing.value?'discover':'style')
  })
}
function selectVersion(version:any) {
  plan.value=version
  dayIndex.value=(version?.day || 1)-1
  locks.value=[...(version?.locks||[])]
}
async function load(id:string, latest=false) {
  const data=await api('trips/'+id)
  previousCity.value=''
  placesCity.value=''
  checkPlaces.value=false
  matches.value=[]
  region.value=''
  trip.value=data
  const s=data.settings
  Object.assign(form,initial,s,{must:s.must.join('、'),avoid:s.avoid.join('、')})
  setPreferences(s)
  localStorage.setItem('trip.last',id)
  step.value=data.versions.length?'result':'confirm'
  selectVersion((latest ? data.versions[0] : current.value) || data.versions[0])
}
async function poll(id:string) {
  jobId.value=id
  while(true) {
    const job=await api('jobs/'+id)
    progress.value=job.message
    if(job.status!=='running') {
      await load(job.trip,job.status==='done')
      if(job.status!=='done') {
        retry.value={id:job.trip,revision:job.revision?JSON.parse(job.revision):null}
        error.value=!job.revision && job.message.includes('排程冲突') ?
          '上次未生成行程，出行条件已保留。可以直接重试。' : job.message
      }
      break
    }
    await new Promise(resolve=>setTimeout(resolve,400))
  }
}
async function submit(id:string, revision?:any) {
  progress.value='正在准备路线'
  await nextTick()
  window.scrollTo(0,0)
  const job=await api('trips/'+id+(revision?'/revise':'/generate'),revision||{})
  await poll(job.id)
}
function retryJob() {
  if(confirmRegion.value) return explore(confirmRegion.value)
  const request = retry.value
  action(()=>submit(request.id,request.revision))
}
function generate() {
  if(confirmRegion.value) return explore(confirmRegion.value)
  action(async()=>{
    if(!form.start || !form.budget || !form.destination.trim()) throw new Error('请补充目的地、日期和全团预算。')
    if(!await checkName(form.destination)) return
    const settings={...form,must:list(form.must),avoid:list(form.avoid),walk_limit:form.walk_limit===''?null:form.walk_limit}
    settings.fare=form.fare==null||String(form.fare)===''?null:Number(form.fare)
    if(settings.fare!==null && settings.fare>form.budget) {
      if(transport.value) transport.value.open=true
      throw new Error('往返交通预留不能超过全团预算。')
    }
    settings.nightly=form.days<2||form.stay==='已安排'||!form.nightly?null:Number(form.nightly)
    if(form.days<2||form.stay==='已安排') settings.rooms=1
    if(settings.walk_limit!==null && (settings.walk_limit<0||settings.walk_limit>40)) throw new Error('每日步行上限应在 0 至 40 公里之间。')
    const created=await api('trips',settings)
    trip.value={id:created.id, settings, versions:[], active:null}
    plan.value=null
    localStorage.setItem('trip.last',created.id)
    await submit(created.id)
  })
}
async function cancel() {
  try {await api('jobs/'+jobId.value+'/cancel',{})} catch {error.value='取消请求失败，请重试。'}
}
function revise() {
  const revision={base_version:plan.value.id,day:dayIndex.value+1,text:change.value,locks:locks.value}
  action(()=>submit(trip.value.id,revision))
}
function save() {
  action(async()=>{
    const result=await api('trips/'+trip.value.id+'/versions/'+plan.value.id+'/activate',{})
    trip.value.active=result.active
    message.value='行程已保存，可在「我的旅行」中再次打开。'
  })
}
function chooseStay(i:number) {
  action(async()=>{
    const result=await api('trips/'+trip.value.id+'/versions/'+plan.value.id+'/stay/'+i,{})
    stay.value.selected=result.selected
    stay.value.manual=true
  })
}
const deleting=ref(''), deleteError=ref('')
async function removeTrip(id:string) {
  if(working.value || deleting.value!==id) return
  working.value=true
  try {
    await api('trips/'+id,undefined,'DELETE')
    history.value=history.value.filter(row=>row.id!==id)
    if(trip.value?.id===id) reset()
    else if(localStorage.getItem('trip.last')===id) localStorage.removeItem('trip.last')
    deleting.value=''
  } catch(e:any) {deleteError.value=e.message}
  finally {working.value=false}
}
function openHistory() {
  deleting.value=deleteError.value=''
  action(async()=>{history.value=await api('trips');show('我的旅行')})
}
function restore(id:string) {
  panel.value?.close()
  action(async()=>{
    await load(id)
    choosing.value=false
    const job=trip.value.job
    if(job && job.status!=='done') await poll(job.id)
  })
}
function reset() {
  previousCity.value=''
  placesCity.value=''
  checkPlaces.value=false
  matchedName.value=''
  region.value=''
  localStorage.removeItem('trip.last')
  trip.value=plan.value=retry.value=null
  error.value=message.value=prompt.value=''
  Object.assign(form,initial,{themes:[]})
  choosing.value=false
  go('start')
}
onMounted(async()=>{
  const last=localStorage.getItem('trip.last')
  if(!last) return
  try {
    const data=await api('trips/'+last)
    if(data.job?.status==='running' && step.value==='start' && !prompt.value) restore(last)
  } catch { localStorage.removeItem('trip.last') }
})
</script>

<template>
<div class="journey" :class="{landing:step==='start'&&!matches.length,route:step==='result', planning:step!=='result' && (step!=='start'||matches.length)}">
  <nav>
    <button class="brand" @click="reset" :disabled="working"><Compass/>TripAgent</button>
    <button :disabled="working" @click="openHistory"><History/>我的旅行</button>
    <button v-if="step==='result'" :disabled="working" @click="reset"><Plus/>新行程</button>
  </nav>
  <main class="workspace" :data-screen="screen" :class="{returning}">
    <div class="wayfinding" v-if="step!=='start'||matches.length">
      <button class="back" @click="back" :disabled="working"><ArrowLeft/>{{step==='result'?'修改出行条件':'上一步'}}</button>
      <ol v-if="stage>=0 && stage<stages.length && !matches.length" aria-label="规划进度">
        <li v-for="(label,i) in stages" :key="label" :aria-current="i===stage?'step':undefined" :class="{passed:i<stage}">{{label}}</li>
      </ol>
    </div>
    <div v-if="working" class="status" role="status"><span class="spin"></span>{{progress||'正在处理'}}<button v-if="jobId" @click="cancel">取消</button></div>
    <div v-if="error||message" class="notice" :class="{bad:error}" role="alert">{{error||message}}
      <button v-if="retry" @click="retryJob">重试</button>
    </div>
    <fieldset :disabled="working" v-if="step!=='result'" :key="screen" class="scene">
      <header v-if="stage>=0 && !matches.length" class="vista" :class="{compact:stage>0}">
        <img v-if="cover" :key="cover.src" :src="cover.src" alt="" referrerpolicy="no-referrer" :style="{objectPosition:cover.position || 'center'}">
        <div class="location">
          <a v-if="preview" :href="mapLink(preview)" target="_blank" rel="noopener" aria-label="在地图上核对目的地"><MapPin/>{{preview.region || preview.name}}<ExternalLink/></a>
          <span v-else><MapPin/>{{locating?'正在定位…':confirmRegion?'待选城市':'目的地'}}</span>
          <strong>{{form.destination || '待确定'}}</strong>
        </div>
        <button type="button" class="switch-city" @click="explore(region)">更换目的地</button>
      </header>
      <div class="caption" v-if="stage>=0 && !matches.length">
        <a v-if="cover" :href="cover.source" target="_blank" rel="noopener" :title="cover.title">
          {{cover.taken ? cover.taken+' 月实拍' : '当地实景'}} · {{cover.author ? cover.author+' · '+cover.license : cover.title}} <ExternalLink/>
        </a>
        <span v-else-if="coverLoading">正在寻找当地风景…</span>
        <span v-else-if="preview">暂未找到合适的实景照，可点地区查看地图</span>
        <span v-else-if="previewName && !locating">暂未定位，请核对地名或补充所在地区</span>
      </div>
      <section v-if="matches.length">
        <h1 tabindex="-1">{{ambiguous?'你想去哪个地方？':'你想去的是这里吗？'}}</h1>
        <p>你输入了「{{form.destination}}」。{{ambiguous?'有多处同名地点，请核对所在地区。':'以下地名读音或写法相近。'}}</p>
        <input v-if="matches.length>5" aria-label="筛选地区" placeholder="按省、市或县筛选" v-model="matchFilter">
        <div class="suggestions match-list">
          <button v-for="m in visibleMatches" :key="m.name" @click="acceptName(m.name)">
            <span><strong>{{m.label}}</strong><small>{{m.area}}</small></span><ArrowRight/>
          </button>
          <p v-if="!visibleMatches.length">未找到匹配地区，请换个关键词。</p>
        </div>
        <button v-if="!ambiguous" class="textlink" @click="acceptName(form.destination)">保留原地名</button>
      </section>
      <form v-else-if="step==='start'" @submit.prevent="parse()">
        <h1 tabindex="-1">这次，想怎么旅行？</h1>
        <p>从一座城、一个村庄，或一件想做的事开始。</p>
        <div class="composer">
          <textarea ref="composer" aria-label="旅行想法" v-model="prompt" rows="2" maxlength="500" placeholder="说说你的旅行想法…" @keydown.ctrl.enter.prevent="parse()"></textarea>
          <div class="try-line" v-if="!prompt"><button type="button" @click="prompt=examples[example];composer?.focus()">{{examples[example]}}</button>
            <button type="button" aria-label="换个例子" @click="example=(example+1)%examples.length"><Shuffle/></button>
          </div>
          <div class="actions"><button type="button" class="textlink" @click="parse(true)"><Compass/>还没想好去哪</button>
          <button class="primary" :disabled="!prompt.trim()">看看建议<ArrowRight/></button></div>
        </div>
      </form>
      <section v-else-if="step==='discover'">
        <h1 tabindex="-1">{{region ? region+'，想先去哪座城？' : '想把时间花在哪儿？'}}</h1>
        <p>{{region ? '选一座出发城市，生成时会一起考虑周边景点。' : '挑几个感兴趣的方向，看看哪座城市更合适。'}}</p>
        <div v-if="!region" class="tags interests"><button v-for="(tag,i) in choices" :key="tag" :aria-pressed="form.themes.includes(tag)" @click="toggleTheme(tag)"><component :is="themeIcons[i]"/>{{tag}}</button></div>
        <div class="suggestions">
          <button v-for="option in suggestions" :key="option.city" @click="choose(option.city)">
            <MapPin/><span class="place-name"><strong>{{option.city}}</strong><small v-if="option.description">{{option.description}}</small></span><ArrowRight/>
          </button>
        </div>
        <form class="manual" @submit.prevent="choose(form.destination)">
          <input id="city" aria-label="自己选城市" placeholder="也可以输入城市、乡镇或村庄" v-model.trim="form.destination" minlength="2" maxlength="100" required>
          <button class="secondary">选这里</button>
        </form>
      </section>
      <form v-else-if="step==='style'" @submit.prevent="reviewMust">
        <h1 tabindex="-1"><span class="sr-only">{{form.destination}} · </span>这趟想怎么玩？</h1>
        <div class="tags interests"><button type="button" v-for="(tag,i) in choices" :key="tag" :aria-pressed="form.themes.includes(tag)" @click="toggleTheme(tag)"><component :is="themeIcons[i]"/>{{tag}}</button></div>
        <p class="advice" aria-live="polite">{{intro}}</p>
        <h3>旅行节奏</h3>
        <div class="pace"><button type="button" v-for="p in ['慢游','适中','充实']" :key="p" :aria-pressed="form.pace===p" @click="form.pace=p">{{p}}</button></div>
        <p class="hint">{{form.pace==='慢游'?'晚些出发，多留时间休息。':form.pace==='充实'?'优先游览重点景点，顺路且时间充裕再加一站。':'上午和下午各有重点，晚餐后可就近散步。'}}</p>
        <details ref="wishes" :open="openWishes">
          <summary>地点与步行偏好<small>{{hasWishes?'已填写':'选填'}}</small><ChevronDown/></summary>
          <div v-if="checkPlaces" class="notice" role="alert">目的地已更换，还要保留之前的必去和避开地点吗？
            <div class="tags"><button type="button" @click="checkPlaces=false">保留地点</button>
            <button type="button" @click="form.must=form.avoid='';checkPlaces=false;corrections={}">清空地点</button></div>
          </div>
          <label>必去地点<input v-model="form.must" @input="corrections={}" placeholder="多个地点用顿号分隔"></label>
          <div v-for="(names,original) in corrections" :key="original">
            <small>「{{original}}」是否指下面的景点？也可以保留原名继续。</small>
            <div class="tags"><button type="button" v-for="name in names" :key="name" @click="replaceMust(String(original),name)">{{name}}</button></div>
          </div>
          <div class="fields">
            <label>避开地点<input v-model="form.avoid" placeholder="地点或关键词"></label>
            <label>每日步行上限（公里）<input type="number" min="0" max="40" step=".1" v-model.number="form.walk_limit" placeholder="不限"></label>
          </div>
        </details>
        <div class="actions"><button class="primary">{{checkPlaces?'核对旧地点':Object.keys(corrections).length?'保留原名并继续':'继续'}}<ArrowRight/></button></div>
      </form>
      <form v-else @submit.prevent="generate" @input="retry=null;error=''">
        <h1 tabindex="-1">确认出行信息</h1>
        <p class="recap">{{form.themes.join('、') || '自由探索'}} · {{form.pace}}</p>
        <div class="fields essentials">
          <label>出发日期<input type="date" required :min="minDate" v-model="form.start"></label>
          <label>全团预算（元）<input id="budget" type="number" required min="1" max="1000000" placeholder="输入总金额" v-model.number="form.budget"></label>
          <label>旅行天数（1～15）<input type="number" required min="1" max="15" v-model.number="form.days"></label>
          <label>同行人数<input type="number" required min="1" max="12" v-model.number="form.travelers" @change="form.rooms=Math.ceil(form.travelers/2)"></label>
        </div>
        <details ref="transport">
          <summary>往返交通与当地出行<small>{{form.arrival===form.departure ? form.arrival : form.arrival+' / '+form.departure}}{{form.fare ? ' · ¥'+form.fare : ''}}</small><ChevronDown/></summary>
          <div class="fields">
            <label>去程<select id="arrival" v-model="form.arrival"><option v-for="m in modes" :key="m">{{m}}</option></select></label>
            <label>返程<select id="departure" v-model="form.departure"><option v-for="m in modes" :key="m">{{m}}</option></select></label>
          </div>
          <div class="fields">
            <label>当地出行<select id="mobility" v-model="form.mobility"><option>智能推荐</option><option value="公共交通">地铁 / 公交</option><option>打车</option><option>自驾</option></select></label>
            <label>预留往返交通（元）<input type="number" min="0" max="1000000" placeholder="留空则另计" v-model.number="form.fare"></label>
          </div>
          <small>{{form.mobility==='自驾'||(form.mobility==='智能推荐' && [form.arrival,form.departure].includes('自驾'))?'自驾会预留停车时间，长途增加休息时间。':'公共交通线路和班次需另行核实。'}}</small>
        </details>
        <details v-if="form.days>1">
          <summary>住宿偏好<small>{{form.days-1}} 晚 · {{form.stay}}{{form.stay!=='已安排' && form.nightly ? ' · ¥'+form.nightly+'/晚' : ''}}</small><ChevronDown/></summary>
          <div class="fields">
            <label>住宿类型<select id="stay" v-model="form.stay"><option v-for="s in lodgings" :key="s">{{s}}</option></select></label>
            <label v-if="form.stay!=='已安排'">房间数<input type="number" required min="1" :max="form.travelers" v-model.number="form.rooms"></label>
          </div>
          <label v-if="form.stay!=='已安排'">每间每晚上限（元）<input type="number" min="1" max="1000000" placeholder="留空按总预算分配" v-model.number="form.nightly"></label>
        </details>
        <p v-if="hasWishes" class="hint">{{[form.must && '必去 '+form.must,form.avoid && '避开 '+form.avoid,form.walk_limit!=null && String(form.walk_limit)!=='' && '每日步行上限 '+form.walk_limit+' km'].filter(Boolean).join(' · ')}}</p>
        <div class="actions">
          <small>{{form.fare ? '已预留往返交通费' : '往返交通费另计'}}{{form.days>1 && form.stay==='已安排'?'，住宿费另计':''}}。<br>规划时向地图和天气服务发送目的地信息。</small>
          <button class="primary">生成行程<ArrowRight/></button>
        </div>
      </form>
    </fieldset>
    <section v-else-if="plan" class="result">
      <header class="trip-hero">
        <div class="scenery" aria-hidden="true">
          <img v-if="cover" :key="cover.src" :src="cover.src" fetchpriority="high" referrerpolicy="no-referrer" alt="" :style="{objectPosition:cover.position || '50% 50%'}">
        </div>
        <div class="hero-copy">
          <small>{{plan.city.region ? plan.city.region+' · ' : ''}}{{draft?'行程草稿':'已保存'}}</small>
          <h1 tabindex="-1">{{plan.city.name}} · {{plan.days.length}} 日游</h1>
          <div>{{plan.days[0].date.slice(5).replace('-',' / ')}} — {{plan.days.at(-1).date.slice(5).replace('-',' / ')}}　{{trip.settings.travelers}} 人同行</div>
        </div>
          <button v-if="canSave" class="primary" :disabled="working" @click="save"><Check/>{{plan.base?'确认调整':'保存行程'}}</button>
      </header>
        <div v-if="trip.versions.length>1" class="versions">
          <button v-for="(v,i) in trip.versions" :key="v.id" :disabled="working" :aria-pressed="plan.id===v.id" @click="selectVersion(v)">版本 {{trip.versions.length-Number(i)}} {{v.id===trip.active?'· 当前':''}}</button>
        </div>
        <div class="travel-grid">
        <TripOverview v-if="stay" :key="plan.id" :stay="stay" :settings="trip.settings" :busy="working" :day="dayIndex" @select="chooseStay"/>
        <div v-else class="budget">
          <strong>全团预算 ¥{{trip.settings.budget}}</strong> · {{plan.cost?'日程估算 '+price(plan.cost):'费用待核实'}}
          <small v-if="!plan.city.demo">时间为建议安排。实际路线、门票、餐厅供应和开放时间待核实。</small>
          <small v-if="plan.city.demo">历史虚构行程，时间及票价均为样例。</small>
        </div>
        <div class="daily">
        <div class="diff" v-if="plan.changes.length && draft">
          <div v-for="c in plan.changes" :key="c.from">{{c.from}} → {{c.to}}</div>
          <span>费用变化 · {{price(current?.cost)}} → {{price(plan.cost)}}</span>
        </div>
        <header ref="dayHeader" class="day-header">
          <div v-if="plan.days.length>5" class="day-picker">
            <select aria-label="选择行程日期" v-model.number="dayIndex">
              <option v-for="(d,i) in plan.days" :key="d.day" :value="Number(i)">第 {{d.day}} 天 · {{d.date.slice(5).replace('-','/')}}</option>
            </select>
          </div>
          <div v-else class="tabs" role="group" aria-label="选择行程日期">
            <button v-for="(d,i) in plan.days" :key="d.day" :aria-label="'第 '+d.day+' 天'" :aria-description="d.date" :aria-pressed="dayIndex===i" @click="dayIndex=Number(i)">
              <span>第 {{d.day}} 天</span><time :datetime="d.date">{{d.date.slice(5).replace('-','/')}}</time>
            </button>
          </div>
          <div class="day-distance"><template v-if="outing">周边一日游 · 直线约 {{outing.km}} 公里</template><template v-else><Footprints/>段间步行 {{activeDay.items.some((i:any)=>i.leg?.estimated===false)?'待核实':activeDay.walk+' km'}}</template></div>
        </header>
        <div v-if="sky && (sky.sunset!=null || sky.rain!=null)" class="light-times">
          <Sunset/><span v-if="sky.sunset!=null">日出 {{clock(sky.sunrise)}} · 日落 {{clock(sky.sunset)}}</span>
          <a v-if="sky.rain!=null" href="https://open-meteo.com/" target="_blank" rel="noopener">最高降水概率 {{sky.rain}}% · Open-Meteo</a>
        </div>
        <p v-if="activeDay.adjustment" class="adjustment" role="status">{{activeDay.adjustment}}</p>
        <div v-if="hotel && dayIndex>0" class="night-link">从{{hotel.name}}出发 · 距{{hotel.links[dayIndex-1].next}}直线约 {{hotel.links[dayIndex-1].out}} 公里</div>
        <h2 v-if="activeDay.summary" class="day-route">{{activeDay.summary}}</h2>
        <details v-if="dailyMap?.entries.length" :key="plan.id+activeDay.date" class="day-map">
          <summary><MapPin/>当天地图<small>地点与餐饮</small><ChevronDown/></summary>
          <ol>
            <li v-for="(entry,i) in dailyMap.entries" :key="i">
              <a :href="entry.url" target="_blank" rel="noopener">
                <span>{{entry.label}}</span><b>{{entry.name}}</b>
                <small v-if="entry.optional || entry.search">{{entry.search?'搜索':'可选'}}</small><ExternalLink/>
              </a>
            </li>
          </ol>
          <div v-if="dailyMap.links.length" class="route-links">
            <small v-if="dailyMap.links.length>1">Google 地图 · 分段路线</small>
            <a v-for="(link,i) in dailyMap.links" :key="i" :href="link.url" target="_blank" rel="noopener">
              {{link.label}}<ExternalLink/>
            </a>
            <small v-if="dailyMap.entries.some(e=>e.search || e.optional)">路线仅包含已定位的固定行程点。</small>
          </div>
        </details>
        <div v-if="outing" class="outbound">
          <strong>{{clock(activeDay.items[0].start-outing.out)}} 从{{baseName}}出发</strong>
          <small>去程约 {{outing.out}} 分钟 · 返程约 {{outing.back}} 分钟</small>
          <small>{{outing.transport ? outing.transport+' · '+outing.transport_note : outing.routed?'OSRM 驾车路线，不含实时路况。':'未取得可用道路路线，按直线距离预估，实际车程可能更长。'}}</small>
        </div>
        <section :key="activeDay.date+plan.id" class="timeline">
          <div v-for="item in activeDay.items" :key="item.key">
            <button class="leg" v-if="item.leg" @click="show('交通安排',item)">{{item.leg.mode}} · {{item.leg.estimated?'约':'预留'}} {{item.leg.minutes}} 分钟<template v-if="item.leg.distance && item.leg.mode==='步行'"> · {{item.leg.distance}} 公里</template><ChevronRight/></button>
            <MealStop v-if="item.food" :food="item.food" title="午餐" :start="item.start" :end="item.end"/>
            <template v-else>
            <div class="stop"><time>{{clock(item.start)}}</time>
              <button class="place" @click="show('活动详情',item)"><strong>{{item.flexible?'弹性时间':item.place.name}}</strong><small>{{outing?'游览共 '+item.place.minutes+' 分钟':'至 '+clock(item.end)+' · '+item.place.minutes+' 分钟'}}{{item.place.price?' · '+price(item.place.price):''}}</small></button>
              <button v-if="!draft && !plan.city.demo" class="lock" :class="{locked:locks.includes(item.key)}" @click="toggle(locks,item.key)" :aria-label="(locks.includes(item.key)?'解锁':'锁定')+item.place.name"><Lock v-if="locks.includes(item.key)"/><LockOpen v-else/></button>
              <button class="more" aria-label="查看详情" @click="show('活动详情',item)"><ChevronRight/></button>
            </div>
            <div class="visit-notes" v-if="item.activity">
              <aside v-if="item.photo" class="photo-note">
                <strong><Camera/>{{item.photo.label}} · {{clock(item.photo.start)}} – {{clock(item.photo.end)}}</strong>
                {{item.photo.tip}}
              </aside>
              <small v-else-if="item.timing" class="timing">{{item.timing}}</small>
              <div v-if="!activeDay.segments">{{item.activity}}</div>
              <aside v-if="item.walk_stop" class="extra-stop">
                <strong>顺路可选 · {{item.walk_stop.name}}</strong>
                <small>{{clock(item.walk_stop.start)}} – {{clock(item.walk_stop.end)}} · 步行单程约 {{item.walk_stop.walk}} 分钟，原路返回</small>
                <div>{{item.walk_stop.activity}}</div>
              </aside>
            </div>
            <template v-if="activeDay.segments">
              <template v-for="(segment,k) in activeDay.segments" :key="segment.start">
                <small v-if="k" class="transfer-note">预留 {{segment.start-activeDay.lunch.end}} 分钟换乘或步行</small>
                <article class="subvisit">
                  <small>{{clock(segment.start)}} – {{clock(segment.end)}} · {{segment.end-segment.start}} 分钟</small>
                  <strong>{{segment.title}}</strong>
                  <aside v-if="segment.photo" class="photo-note">
                    <strong><Camera/>{{segment.photo.label}} · {{clock(segment.photo.start)}} – {{clock(segment.photo.end)}}</strong>
                    {{segment.photo.tip}}
                  </aside>
                  <div>{{segment.activity}}</div>
                </article>
                <MealStop v-if="!k" :food="activeDay.lunch" title="午餐" :start="activeDay.lunch.start" :end="activeDay.lunch.end"/>
              </template>
            </template>
            </template>
          </div>
        </section>
        <div v-if="outing" class="outbound">
          <strong>{{clock(activeDay.items[0].end)}} 返程 · 预计 {{clock(activeDay.items[0].end+outing.back)}} 回到{{baseName}}</strong>
          <small>地图标记可能是峰顶或湖心，请核对游客入口、开放情况和末班接驳时间。</small>
          <a v-if="activeDay.items[0].route_source" :href="activeDay.items[0].route_source" target="_blank" rel="noopener">景区参考 <ExternalLink/></a>
        </div>
        <MealStop v-if="activeDay.dinner" :food="hotel?.dinners?.[dayIndex] || activeDay.dinner" title="晚餐" :start="activeDay.dinner.start" :end="activeDay.dinner.end"/>
        <aside v-if="evening?.place" class="evening">
          <small><MoonStar/>{{evening.required?'夜游':'可选夜游'}} · {{clock(evening.start)}} – {{clock(evening.end)}}</small>
          <strong>{{evening.place.name}}</strong>
          <div>{{evening.activity}}</div>
          <small><template v-if="evening.continuation">原街区短线 · 无需换乘</template><template v-else>从{{evening.anchor}}附近步行单程约 {{evening.walk}} 分钟</template><span v-if="evening.home_km!=null"> · 距住处直线约 {{evening.home_km}} 公里</span></small>
          <small>{{evening.checked?'已参考地图开放时段，请复核当晚安排。':'开放时间待核实，出发前请确认。'}}</small>
        </aside>
        <p v-else-if="evening?.rest" class="night-rest"><MoonStar/>{{evening.rest}}</p>
        <div v-if="hotel && hotel.links[dayIndex]" class="night-link">今晚住 · {{hotel.name}}<small>距{{hotel.links[dayIndex].last}}直线约 {{hotel.links[dayIndex].back}} 公里，次日从这里出发。</small></div>
        <div v-else-if="stay && dayIndex===plan.days.length-1 && stay.outgoing!=='待定'" class="night-link">返程 · {{stay.outgoing}}</div>
        <details v-if="alternatives.length" class="nearby">
          <summary>还有哪些周边景点？</summary>
          <small>从{{baseName}}出发。加入必去后可核对条件并生成新行程，原行程保留。请先核实景点是否开放。</small>
          <div class="trip-row" v-for="r in alternatives" :key="r.place.id">
            <a :href="mapLink(r.place)" target="_blank" rel="noopener">{{r.place.name}} <ExternalLink/><small>{{r.place.category}} · 直线 {{r.km}} 公里 · {{r.out?(r.routed?'驾车':'估算')+'约 '+r.out:'建议游览 '+r.place.minutes}} 分钟</small><small v-if="r.note">{{r.note}}</small></a>
            <button class="textlink" :disabled="working" @click="addOuting(r.place.name)">加入必去</button>
          </div>
        </details>
        <div class="adjust" v-if="!draft && !plan.city.demo">
          <h3>调整第 {{dayIndex+1}} 天</h3><small>点击锁形图标保留活动。修改只应用于所选日期。</small>
          <div><input aria-label="修改要求" v-model="change"><button class="secondary" :disabled="working||!change.trim()" @click="revise"><RefreshCcw/>预览调整</button></div>
        </div>
        <div v-if="plan.days.length>1" class="day-pager" role="group" aria-label="按天翻页">
          <button :disabled="dayIndex===0" @click="turnDay(dayIndex-1)"><ArrowLeft/>前一天</button>
          <span aria-live="polite">{{dayIndex+1}} / {{plan.days.length}}</span>
          <button :disabled="dayIndex===plan.days.length-1" @click="turnDay(dayIndex+1)">后一天<ArrowRight/></button>
        </div>
        <small v-if="!plan.city.demo" class="credits"><a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a> · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener">地图纠错</a>
          <template v-if="cover"><br>封面 · <a :href="cover.source" target="_blank" rel="noopener">{{cover.title}}</a>
            <span v-if="cover.taken"> · {{cover.taken}} 月拍摄</span>
            <span v-if="cover.author"> · {{cover.author}} · {{cover.license}} · 已裁切并叠加渐变</span>
          </template>
        </small>
        </div></div>
    </section>
  </main>
  <JourneySky :scene="screen"/>
</div>
<dialog ref="panel" @click.self="panel?.close()">
  <section>
    <div class="headline"><h2>{{drawer}}</h2><button aria-label="关闭" @click="panel?.close()"><X/></button></div>
    <template v-if="drawer==='我的旅行'">
      <p v-if="!history.length">生成第一份行程后，可以在这里找回草稿和保存的版本。</p>
      <div class="trip-row" v-for="row in history" :key="row.id">
        <template v-if="deleting!==row.id">
          <button class="history" :disabled="working" @click="restore(row.id)"><span>{{row.settings.destination}} · {{row.settings.days}} 天<small>{{row.settings.start}} · {{row.active?'已保存':'草稿'}}</small></span><ChevronRight/></button>
          <button class="danger" :disabled="working" @click="deleting=row.id;deleteError=''">删除</button>
        </template>
        <div v-else class="removal">
          <strong>删除 {{row.settings.start}} 的{{row.settings.destination}}行程？</strong>
          <small>所有草稿和保存的版本都会删除，无法恢复。</small>
          <p v-if="deleteError" role="alert">{{deleteError}}</p>
          <div class="actions"><button :disabled="working" @click="deleting=''">取消</button><button class="danger" :disabled="working" @click="removeTrip(row.id)">确认删除</button></div>
        </div>
      </div>
    </template>
    <template v-if="drawer==='活动详情'">
      <h3>{{detail.place.name}}</h3>
      <p>{{clock(detail.start)}} – {{clock(detail.end)}} · {{detail.reason}}</p>
      <p v-if="detail.interest">{{detail.interest}}。仅用于参考线上关注度，现场客流未知。</p>
      <p>开放时间 · {{detail.place.opening?.map(clock).join(' – ')||detail.place.opening_note||'待核实'}}</p>
      <a v-if="detail.place.hours_url" :href="detail.place.hours_url" target="_blank" rel="noopener">核对开放时间 <ExternalLink/></a>
      <p>单人费用 · {{price(detail.place.price)}}</p>
      <p>{{detail.place.source}} · {{detail.place.updated||'更新时间未知'}}</p>
      <a v-if="detail.place.source_url" :href="detail.place.source_url" target="_blank" rel="noopener">查看来源 <ExternalLink/></a>
    </template>
    <template v-if="drawer==='交通安排'"><p>前往 {{detail.place.name}} · {{detail.leg.minutes}} 分钟</p><p>{{detail.leg.source}}</p><p>每人费用 · {{price(detail.leg.price)}}</p></template>
  </section>
</dialog>
</template>

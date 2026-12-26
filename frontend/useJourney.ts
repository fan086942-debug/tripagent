import {computed, onMounted, reactive, ref, nextTick, watch} from 'vue'
import {inject,provide,type InjectionKey} from 'vue'
import {useRoute,useRouter} from 'vue-router'
import {api} from './useApi'
import {useJobs} from './useJobs'
import {useHistory} from './useHistory'
import type {Trip,Version,Item,RouteStop,RouteIntent} from './types'
import {Mountain, Landmark, Utensils, Camera} from 'lucide-vue-next'
import {recommend, cityFrom, advice, regionOf, regionalChoices} from './suggestions'
import {useCover, type City} from './useCover'

function createJourney(username:string){
const router=useRouter(),route=useRoute()
const lastKey='trip.last:'+username, draftKey='trip.input:'+username
const choices = ['自然','文化','美食','摄影']
const themeIcons = [Mountain,Landmark,Utensils,Camera]
const examples = ['两个人周末去泉州，想逛古城、吃小吃','想去大理玩三天，看湖、骑行，慢一点','去青岛两天，想沿海拍照，预算 3000 元']
const example = ref(0)
const composer = ref<HTMLTextAreaElement>()
const modes=['待定','飞机','高铁','火车','自驾','大巴','当地出发']
const lodgings=['智能推荐','经济酒店','舒适酒店','民宿','青旅','度假酒店','已安排']
const initial = {origin:'',return_to:'',stops:[] as RouteStop[],destination:'',landscape:'',start:'',days:2,travelers:2,budget:null as number|null,
  stay:'智能推荐',rooms:1,nightly:null as number|null,fare:null as number|null,arrival:'待定',departure:'待定',mobility:'智能推荐',
  themes:[] as string[],pace:'适中',walk_limit:null as number|null,must:'',avoid:''}
const form=reactive({...initial,themes:[] as string[]})
type Step='start'|'discover'|'style'|'confirm'|'result'
const step=computed(()=>route.name as Step)
const choosing=ref(false)

const prompt=ref(''),message=ref(''),error=ref('')
const region=ref('')
const comparison=ref<string[]>([]), sideTrips=ref<string[]>([])
const multi=computed(()=>form.stops.length>1)
const routeTitle=computed(()=>multi.value?form.stops.map(s=>s.city).join(' → '):form.destination)
watch(()=>form.stops[0]?.city,city=>{if(city && multi.value) form.destination=city})
const matchingStop=ref(-1)
const matchingLabel=computed(()=>form.stops[matchingStop.value]?.city || form.destination)
function acceptRegionRoute(){
  const days=Math.max(2,form.days)
  form.stops=suggestions.value.slice(0,2).map(({city},i)=>({city,days:i?Math.floor(days/2):Math.ceil(days/2),transport:'智能推荐'}))
  form.destination=form.stops[0].city
  form.days=days
  go('style')
}
function leaveRoute(){
  form.stops=[]
  sideTrips.value=[]
  choosing.value=false
  go('start')
}
type Match={name:string,label:string,area:string,exact:boolean}
const matches=ref<Match[]>([]), matchFilter=ref(''), matchedName=ref('')
const visibleMatches=computed(()=>matches.value.filter(m=>[m.name,m.label,m.area].some(text=>text.includes(matchFilter.value.trim()))))
const ambiguous=computed(()=>matches.value.some(m=>m.exact))
const corrections=ref<Record<string,string[]>>({})
const baseName=computed(()=>activeCity.value?.level && activeCity.value.level!=='城市' ? activeCity.value.name : activeCity.value?.name.replace(/市$/,'')+'市区')
const suggestions=computed(()=>comparison.value.length ? comparison.value.map(city=>({city,description:advice(city,[])})) : region.value ? regionalChoices(region.value) : recommend(prompt.value,form.themes))
const confirmRegion=computed(()=>regionOf(form.destination))
const intro=computed(()=>multi.value?'各站共用旅行偏好，转城当天会为交通留出时间。':advice(form.destination,form.themes))
const travelToday=()=>new Date(Date.now()+8*3600000).toISOString().slice(0,10)
const minDate=ref(travelToday())
function refreshDate(){minDate.value=travelToday()}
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

try {
  const saved=JSON.parse(sessionStorage.getItem(draftKey)||'null')
  if(saved) {
    Object.assign(form,saved.form)
    comparison.value=saved.comparison||[]
    sideTrips.value=saved.sideTrips||[]
    prompt.value=saved.prompt
    region.value=saved.region
    choosing.value=saved.choosing
    previousCity.value=saved.previousCity
    previousStep.value=saved.previousStep
    checkPlaces.value=saved.checkPlaces
    openWishes.value=hasWishes.value || checkPlaces.value
  }
} catch {sessionStorage.removeItem(draftKey)}
watch([form,prompt,region,sideTrips,comparison,choosing,previousCity,previousStep,checkPlaces],()=>{
  sessionStorage.setItem(draftKey, JSON.stringify({form,comparison:comparison.value,sideTrips:sideTrips.value,prompt:prompt.value,region:region.value,
    choosing:choosing.value,previousCity:previousCity.value,previousStep:previousStep.value,checkPlaces:checkPlaces.value}))
})
watch(screen,(next,previous)=>{
  if(next==='style') openWishes.value=Boolean(hasWishes.value || checkPlaces.value)
  if(previous!=='matches') returning.value=next!=='matches' && steps.indexOf(next)<steps.indexOf(previous)
})
function go(next:Step) {
  matches.value=[]
  matchingStop.value=-1
  matchFilter.value=''
  corrections.value={}
  void router.push({name:next})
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
  if(multi.value && matchingStop.value>=0){
    form.stops[matchingStop.value].city=name
    matchingStop.value=-1
    matches.value=[]
    matchFilter.value=''
    return
  }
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
  form.stops=[]
  sideTrips.value=[]
  if(city.trim().length<2) return
  if(/出发|[、→]|再去|顺便|返程|^.{2,6}和.{2,6}$/.test(city) && city.length>=5){
    prompt.value=city
    return parse()
  }
  if(regionOf(city)) return explore(regionOf(city))
  form.destination=city.trim()
  action(async()=>{if(await checkName(form.destination)) finishChoice()})
}
function reviewMust() {
  if(checkPlaces.value) { if(wishes.value) wishes.value.open=true; return }
  if(multi.value || !form.must.trim() || Object.keys(corrections.value).length) return go('confirm')
  action(async()=>{
    const names=[...new Set(list(form.must))].slice(0,15)
    const hints=await Promise.all(names.map(async name=>[name,await api<string[]>('matches?landmark=true&q='+encodeURIComponent(name))]))
    corrections.value=Object.fromEntries(hints.filter(([,items])=>items.length))
    if(!Object.keys(corrections.value).length) go('confirm')
    else if(wishes.value) wishes.value.open=true
  })
}
function replaceMust(oldName:string, name:string) {
  form.must=list(form.must).map(v=>v===oldName?name:v).join('、')
  delete corrections.value[oldName]
}

const trip=ref<Trip|null>(null), plan=ref<Version|null>(null), dayIndex=ref(0)
const panel=ref<HTMLDialogElement>(), detail=ref<Item>(), drawer=ref('')
const locks=ref<string[]>([]), change=ref('')
const {question,working,jobId,retry,phase,progress,action,poll,submit,cancel}=useJobs(load,error,message)
const {history,deleting,deleteError,refresh,removeTrip}=useHistory(trip,working,reset,lastKey)
const activeDay = computed(()=>plan.value?.days[dayIndex.value])
const segment=computed(()=>plan.value?.segments?.find(s=>s.start_day<=dayIndex.value+1 && dayIndex.value+1<s.start_day+s.days))
const activeCity=computed(()=>segment.value?.city || plan.value?.city)
const localIndex=computed(()=>dayIndex.value+1-(segment.value?.start_day || 1))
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
const evening = computed(()=>hotel.value?.evenings?.[localIndex.value] ?? activeDay.value?.evening)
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
},{immediate:true})
const {photo:cover, loading:coverLoading, retry:retryCover} = useCover(
  computed(()=>step.value==='result' ? activeCity.value : preview.value || (previewName.value ? {name:previewName.value} : undefined)),
  computed(()=>step.value==='result' ? activeDay.value?.date || minDate.value : form.start || minDate.value))
const stages = ['旅行偏好','出行信息']
const stage = computed(()=>steps.indexOf(step.value)-steps.indexOf('style'))
const stay = computed(()=>segment.value?.stay || plan.value?.stay_plan)
const hotel = computed(()=>stay.value?.options[stay.value.selected])
const outing = computed(()=>activeDay.value?.outing)
const alternatives = computed(()=>segment.value?[]:(plan.value?.alternatives ?? plan.value?.city.excursions ?? []).filter((r)=>
  !plan.value!.days.some((day)=>day.items.some((i)=>i.place.name===r.place.name))))
function addOuting(name:string) {
  form.must=[...new Set([...list(form.must),name])].join('、')
  go('confirm')
}
const current = computed(()=>trip.value?.versions.find((v)=>v.id===trip.value!.active))
const draft = computed(()=>plan.value && plan.value.id!==trip.value?.active)
const canSave = computed(()=>draft.value && plan.value!.base===trip.value!.active)
const clock = (minutes:number)=>String(Math.floor(minutes/60)).padStart(2,'0')+':'+String(minutes%60).padStart(2,'0')
const price = (range?:number[]|null)=>range ? (range[1] ? '¥'+range.join(' – ') : '免费') : '待核实'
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
function show(name:string, item?:Item) {
  drawer.value=name
  detail.value=item
  panel.value?.showModal()
}
async function parse(undecided=false) {
  comparison.value=[]
  sideTrips.value=[]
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
    const result=await api<{fields:Partial<typeof initial>,route?:RouteIntent}>('intake',{text:prompt.value,destination:''})
    Object.assign(form,initial,{themes:[]},result.fields)
    setPreferences(result.fields)
    form.rooms=Math.ceil(form.travelers/2)
    if(result.route?.kind==='unknown' && result.route.warning) throw new Error(result.route.warning)
    if(undecided){form.stops=[];return explore()}
    const intent=result.route
    if(intent){
      form.origin=intent.origin
      form.return_to=intent.return_to
      sideTrips.value=intent.side_trips
      if(intent.kind==='compare'){comparison.value=intent.cities;return explore()}
      if(intent.kind==='unknown') return explore()
      if(intent.kind==='multi'){
        if(intent.warning && form.days<=15) {
          form.stops=[]
          throw new Error(intent.warning)
        }
        if(form.days>15) throw new Error(intent.warning || '行程超过15天，请减少停留天数。')
        region.value=''
        choosing.value=false
        go('style')
        message.value=intent.warning || ''
        return
      }
    }
    form.destination=intent?.cities[0] || cityFrom(prompt.value,result.fields.destination)
    region.value=regionOf(form.destination)
    if(region.value) return explore(region.value)
    choosing.value=!form.destination
    if(!choosing.value && !await checkName(form.destination)) return
    go(choosing.value?'discover':'style')
  })
}
function selectVersion(version:Version) {
  plan.value=version
  dayIndex.value=(version?.day || 1)-1
  locks.value=[...(version?.locks||[])]
}
async function load(id:string, latest=false) {
  const data=await api<Trip>('trips/'+id)
  previousCity.value=''
  placesCity.value=''
  checkPlaces.value=false
  matches.value=[]
  region.value=''
  trip.value=data
  comparison.value=[]
  sideTrips.value=[]
  const s=data.settings
  Object.assign(form,initial,s,{stops:s.stops?.map(stop=>({...stop}))||[],must:s.must.join('、'),avoid:s.avoid.join('、')})
  setPreferences(s)
  localStorage.setItem(lastKey,id)

  const requested=!latest && route.params.id===id
    ? data.versions.find(v=>v.id===route.query.version) : undefined
  if(data.versions.length){
    selectVersion(requested || (latest ? data.versions[0] : current.value) || data.versions[0])
    const day=Number(route.query.day)-1
    if(requested?.days[day]) dayIndex.value=day
  } else plan.value=null
  if(data.versions.length) {
    if(route.params.id!==id) await router.push({name:'result',params:{id}})
  } else if(step.value!=='confirm') await router.replace({name:'confirm'})
}
function retryJob() {
  if(confirmRegion.value) return explore(confirmRegion.value)
  const request = retry.value
  if(request) action(()=>submit(request.id,request.revision))
}
function generate() {
  if(confirmRegion.value) return explore(confirmRegion.value)
  action(async()=>{
    refreshDate()
    if(form.start && form.start<minDate.value) throw new Error('出发日期已过，请选择今天或以后的日期（北京时间）。')
    if(!form.start || !form.budget || !form.destination.trim()) throw new Error('请补充目的地、日期和全团预算。')
    if(multi.value){
      if(new Set(form.stops.map(s=>s.city.replace(/市$/,'')).map(s=>s.trim())).size!==form.stops.length) throw new Error('行程中有重复城市，请返回调整路线。')
      for(const [i,stop] of form.stops.entries()){
        const options=await api<Match[]>('matches?q='+encodeURIComponent(stop.city))
        if(options.length===1 && options[0].exact) stop.city=options[0].name
        else if(options.length && !options.some(m=>m.name===stop.city && m.exact)){
          matchingStop.value=i
          matches.value=options
          window.scrollTo(0,0)
          return
        }
      }
      form.destination=form.stops[0].city
    }else if(!await checkName(form.destination)) return
    const settings={...form,must:list(form.must),avoid:list(form.avoid),walk_limit:String(form.walk_limit)===''?null:form.walk_limit}
    settings.fare=form.fare==null||String(form.fare)===''?null:Number(form.fare)
    if(settings.fare!==null && settings.fare>form.budget) {
      if(transport.value) transport.value.open=true
      throw new Error('往返交通预留不能超过全团预算。')
    }
    settings.nightly=form.days<2||form.stay==='已安排'||!form.nightly?null:Number(form.nightly)
    if(form.days<2||form.stay==='已安排') settings.rooms=1
    if(settings.walk_limit!==null && (settings.walk_limit<0||settings.walk_limit>40)) throw new Error('每日步行上限应在 0 至 40 公里之间。')
    const created=await api<{id:string}>('trips',settings)
    trip.value={id:created.id, settings:{...settings,budget:form.budget}, versions:[], active:null}
    plan.value=null
    localStorage.setItem(lastKey,created.id)
    await submit(created.id)
  })
}
function revise() {
  const revision={base_version:plan.value!.id,day:dayIndex.value+1,text:change.value,locks:locks.value}
  action(()=>submit(trip.value!.id,revision))
}
function save() {
  action(async()=>{
    const result=await api<{active:string}>('trips/'+trip.value!.id+'/versions/'+plan.value!.id+'/activate',{})
    trip.value!.active=result.active
    message.value='行程已保存，可在「我的旅行」中再次打开。'
  })
}
function chooseStay(i:number) {
  action(async()=>{
    const result=await api<{selected:number}>('trips/'+trip.value!.id+'/versions/'+plan.value!.id+'/stay/'+i,{})
    stay.value!.selected=result.selected
    stay.value!.manual=true
  })
}
function openHistory() {
  deleting.value=deleteError.value=''
  action(async()=>{await refresh();show('我的旅行')})
}
function restore(id:string) {
  panel.value?.close()
  action(async()=>{
    await load(id)
    choosing.value=false
    const job=trip.value!.job
    if(job && job.status!=='done') await poll(job.id)
  })
}
function reset() {
  comparison.value=[]
  sideTrips.value=[]
  previousCity.value=''
  placesCity.value=''
  checkPlaces.value=false
  matchedName.value=''
  region.value=''
  localStorage.removeItem(lastKey)
  trip.value=plan.value=retry.value=null
  error.value=message.value=prompt.value=''
  Object.assign(form,initial,{themes:[]})
  choosing.value=false
  go('start')
}

function resume(){
  const id=String(route.params.id||'')
  if(step.value==='result'){
    if(!/^[a-f0-9-]{32,36}$/i.test(id)) {void router.replace('/');return}
    if(trip.value?.id!==id || !plan.value) {
      plan.value=null
      restore(id)
    }
  } else if(['style','confirm'].includes(step.value) && !form.destination){
    if(previousCity.value) form.destination=previousCity.value
    else void router.replace({name:'start'})
  }
}
watch([dayIndex,plan,change,()=>locks.value.join(',')],()=>{question.value=''})
watch([dayIndex,plan,()=>route.params.id],()=>{
  if(step.value!=='result' || route.params.id!==trip.value?.id || !plan.value) return
  const query={day:String(dayIndex.value+1),version:plan.value.id}
  if(route.query.day!==query.day || route.query.version!==query.version)
    void router.replace({name:'result',params:{id:trip.value.id},query})
})
watch(()=>route.path,()=>{
  matches.value=[]
  if(!working.value) {message.value=error.value='';retry.value=null;resume()}
})
onMounted(async()=>{
  resume()
  const last=localStorage.getItem(lastKey)
  if(!last || step.value!=='confirm') return
  try {
    const data=await api<Trip>('trips/'+last)
    if(data.job?.status==='running' && step.value==='confirm') restore(last)
  } catch { /* Leave the user's inputs available for another attempt. */ }
})
return {
  activeCity,segment,localIndex,multi,routeTitle,sideTrips,comparison,acceptRegionRoute,leaveRoute,matchingLabel,
  acceptName, activeDay, addOuting, alternatives, ambiguous, back, baseName, canSave,
  cancel, change, checkPlaces, choices, choose, chooseStay, clock, composer,
  confirmRegion, corrections, cover, coverLoading, retryCover, current, dayHeader, dayIndex, deleteError,
  deleting, detail, draft, drawer, error, evening, example, examples,
  explore, form, generate, hasWishes, history, hotel, intro, jobId,
  locating, locks, lodgings, matchFilter, matches, message, minDate, refreshDate, question, modes,
  openHistory, openWishes, outing, panel, parse, phase, plan, preview,
  previewName, price, progress, prompt, region, removeTrip, replaceMust, reset,
  restore, retry, retryJob, returning, reviewMust, revise, save, screen,
  selectVersion, show, sky, stage, stages, stay, step, suggestions,
  themeIcons, toggle, toggleTheme, transport, trip, turnDay, visibleMatches, wishes,
  working
}
}
const key:InjectionKey<ReturnType<typeof createJourney>>=Symbol('journey')
export function provideJourney(username:string){
  const journey=createJourney(username)
  provide(key,journey)
  return journey
}
export function useJourney(){return inject(key)!}

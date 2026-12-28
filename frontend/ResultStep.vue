<script setup lang="ts">
import './trip.css'
import {CalendarDays, Users, MapPin, Clock, Footprints, Map as MapIcon, ArrowLeft, ArrowRight, RefreshCcw, Check, ExternalLink} from 'lucide-vue-next'
import {mapLink} from './maps'
import DayCard from './DayCard.vue'
import DayDetails from './DayDetails.vue'
import TripOverview from './TripOverview.vue'
import ResultStay from './ResultStay.vue'
import StopSpotlight from './StopSpotlight.vue'
import {provideDayPhotos} from './FirstPhoto.vue'
import JourneyMap from './JourneyMap.vue'
import {useJourney} from './useJourney'
const {activeCity,segment,localIndex,baseName, trip, plan, dayIndex, locks, change, question, working, activeDay, back, stay, hotel, alternatives, addOuting, current, draft, canSave, clock, price, selectVersion, revise, save, chooseStay}=useJourney()

import {computed,nextTick,ref,watch} from 'vue'
provideDayPhotos(()=>trip.value?.id)
const missingInfo=computed(()=>activeCity.value?.retrieval?.missing?.join('、') || '地点')
const replies=computed(()=>{
  if(/锁定|景点全名/.test(question.value)) return ['修改要求']
  if(/饭|餐|店|换一家/.test(change.value)) return ['午饭换一家','晚饭换一家']
  const avoid=change.value.match(/(?:不要|排除|避开|不去)(室内|室外|户外)/)
  if(avoid) return ['上午','下午','全天'].map(period=>period+'避开'+avoid[1])
  return ['上午换室内','下午换室内','午饭换一家','晚饭换一家']
})
const clarification=ref<HTMLElement>()
const requestInput=ref<HTMLInputElement>()
watch(question,value=>{
  if(value){
    clarification.value?.focus({preventScroll:true})
    clarification.value?.scrollIntoView({block:'center'})
  }
},{flush:'post'})
function answer(text:string){
  question.value=''
  change.value=text
  requestInput.value?.focus()
}
import {useMapProvider} from './useMapProvider'
const {provider}=useMapProvider(()=>activeCity.value)
const activeKey=ref('')
const daily=ref<HTMLElement>()
const dates=ref<HTMLElement>()
const stack=ref<HTMLElement>()
const detailColumn=ref<HTMLElement>()
const expanded=ref(-1)
const lockedCount=computed(()=>activeDay.value?.items.filter(item=>locks.value.includes(item.key)).length || 0)
const dateRange=computed(()=>{
  const days=plan.value?.days
  if(!days?.length) return ''
  const start=days[0].date,end=days[days.length-1].date
  const until=start===end ? '' : ' – '+end.slice(start.slice(0,4)===end.slice(0,4)?5:0)
  return (start+until).replaceAll('-','.')
})
const count=computed(()=>plan.value?.days.reduce((n,d)=>n+d.items.filter(i=>!i.food && !i.flexible).length,0))
const walk=computed(()=>{
  const days=plan.value?.days || []
  if(days.some(d=>d.items.some(i=>i.leg?.estimated===false))) return '待核实'
  return Number(days.reduce((n,d)=>n+d.walk,0).toFixed(2))+' km'
})
watch(activeDay,day=>{
  activeKey.value=day?.items.find(i=>!i.food && !i.flexible)?.key || ''
  change.value=''
  expanded.value=-1
}, {immediate:true,flush:'sync'})
watch([dates,dayIndex],()=>{
  const row=dates.value
  const tab=row?.querySelector<HTMLElement>('[aria-current]')
  if(row && tab) row.scrollLeft=tab.offsetLeft-(row.clientWidth-tab.offsetWidth)/2
},{flush:'post'})
function alignCard(){
  const list=stack.value
  const card=list?.querySelector<HTMLElement>('.day-card.selected')
  if(!list || !card || list.scrollHeight<=list.clientHeight) return false
  list.scrollTop+=card.getBoundingClientRect().top-list.getBoundingClientRect().top
  return true
}
watch([stack,plan],alignCard,{flush:'post'})
function activate(index:number,key?:string){
  dayIndex.value=index
  if(key) activeKey.value=key
}
async function preview(index:number,key:string){
  activate(index,key)
  await nextTick()
  const detail=detailColumn.value?.querySelector('.spotlight')
  if(detail && (detail.getBoundingClientRect().top<0 || detail.getBoundingClientRect().top>innerHeight*.7))
    detail.scrollIntoView({block:'start'})
}
async function jump(index:number){
  activate(index)
  await nextTick()
  const heading=daily.value?.querySelector<HTMLElement>('.day-card.selected .select-day')
  heading?.focus({preventScroll:true})
  if(alignCard()) dates.value?.scrollIntoView({block:'nearest'})
  else heading?.scrollIntoView({block:'start'})
}
function expand(index:number){
  activate(index)
  expanded.value=expanded.value===index?-1:index
}
async function adjustDay(index:number){
  activate(index)
  await nextTick()
  requestInput.value?.focus()
}
async function selectStop(key:string,fromPreview=false){
  activeKey.value=key
  if(fromPreview && window.innerWidth<=910) return
  const selector='.day-card.selected [data-map-key="'+CSS.escape(key)+'"]'
  if(!daily.value?.querySelector(selector)){
    expanded.value=dayIndex.value
    await nextTick()
  }
  daily.value?.querySelector<HTMLElement>(selector)?.scrollIntoView({block:window.innerWidth<=910?'center':'nearest'})
}
function follow(event:Event){
  const key=(event.target as HTMLElement).closest<HTMLElement>('[data-map-key]')?.dataset.mapKey
  if(key) activeKey.value=key
}
function interval(start?:number|null,end?:number|null){
  return start==null?'':clock(start)+(end==null?'':' – '+clock(end))
}
</script>
<template>
  <section v-if="plan && trip && activeDay && activeCity" class="result">
    <header class="trip-hero">
      <h1 tabindex="-1">{{plan.segments?.map(s=>s.city.name).join(' → ') || plan.city.name}} {{plan.days.length}}天{{plan.days.length>1?(plan.days.length-1)+'晚':''}}行程</h1>
      <span class="trip-date"><CalendarDays/>{{dateRange}}</span>
      <span><Users/>{{trip.settings.travelers}} 人</span>
      <span v-if="trip.settings.origin || trip.settings.return_to">{{trip.settings.origin?'从'+trip.settings.origin+'出发':''}} {{trip.settings.return_to?'返回'+trip.settings.return_to:''}}</span>
      <span class="trip-themes" v-if="trip.settings.themes?.length">{{trip.settings.themes.join(' · ')}}</span>
      <select v-if="plan.days.length>5" aria-label="跳转到日期" class="jump-date" :value="dayIndex"
        @change="jump(Number(($event.target as HTMLSelectElement).value))">
        <option v-for="(day,i) in plan.days" :key="day.date" :value="i">D{{day.day}} · {{day.date.slice(5)}}</option>
      </select>
      <span class="save-state">{{trip.id.startsWith('sample-')?'旅行案例':draft?'行程草稿':'已保存'}}</span>
      <button v-if="canSave" class="primary" :disabled="working" @click="save"><Check/>{{plan.base?'确认调整':'保存行程'}}</button>
    </header>
    <div v-if="trip.versions.length>1" class="versions">
      <button v-for="(v,i) in trip.versions" :key="v.id" :disabled="working" :aria-pressed="plan.id===v.id" @click="selectVersion(v)">版本 {{trip.versions.length-Number(i)}} {{v.id===trip.active?'· 当前':''}}</button>
    </div>

    <section class="diff" v-if="plan.base && draft" aria-live="polite">
      <strong>第 {{plan.day}} 天 · 调整预览</strong>
      <div v-for="c in plan.changes" :key="c.key || c.from">
        <del>{{c.from}} {{interval(c.start_before,c.end_before)}}</del> → <b>{{c.to}} {{interval(c.start_after,c.end_after)}}</b>
        <small v-if="c===plan.changes[0] && c.walk_before!=null && c.walk_after!=null && c.walk_before!==c.walk_after">全天步行 {{c.walk_before}} → {{c.walk_after}} km</small>
      </div>
      <span v-if="!plan.changes.length">没有可行的改动，原安排已保留。</span>
      <small v-if="current?.cost && plan.cost">费用估算 · {{price(current.cost)}} → {{price(plan.cost)}}</small>
      <button v-if="current" class="textlink" @click="selectVersion(current)">返回原安排</button>
    </section>
    <p v-if="activeCity?.retrieval?.complete === false" class="adjustment" role="status">
      {{ activeCity.name }}的部分资料暂时未能获取，请在出发前核对{{ missingInfo }}信息。
    </p>

    <div class="travel-grid">
      <section class="daily" ref="daily" aria-label="每日行程">
        <nav v-if="plan.days.length>1" class="date-strip" aria-label="按日期查看行程" ref="dates">
          <button v-for="(day,i) in plan.days" :key="day.date" :aria-current="dayIndex===i?'date':undefined"
            :title="day.summary || day.date" @click="jump(i)">
            <b>Day {{day.day}}</b><time :datetime="day.date">{{day.date.slice(5).replace('-','/')}}</time>
          </button>
        </nav>
        <div class="day-stack" ref="stack">
          <DayCard v-for="(day,i) in plan.days" :key="plan.id+'-'+day.day" :day="day"
            :segment="plan.segments?.find(s=>s.start_day<=day.day && day.day<s.start_day+s.days)"
            :expanded="expanded===i" :selected-key="activeKey" @select="activate(i,$event)" @preview="preview(i,$event)" @expand="expand(i)" @adjust="adjustDay(i)">
            <DayDetails v-if="expanded===i && dayIndex===i" :active-key="activeKey" @click="follow" @focusin="follow"/>
          </DayCard>
        </div>
        <div v-if="plan.days.length>1" class="day-pager" role="group" aria-label="按天翻页">
          <button :disabled="dayIndex===0" @click="jump(dayIndex-1)"><ArrowLeft/>前一天</button>
          <span aria-live="polite">{{dayIndex+1}} / {{plan.days.length}}</span>
          <button :disabled="dayIndex===plan.days.length-1" @click="jump(dayIndex+1)">后一天<ArrowRight/></button>
        </div>
        <div class="adjust" v-if="!draft && !plan.city.demo">
          <h3>调整第 {{dayIndex+1}} 天 <span v-if="lockedCount">已锁定 {{lockedCount}} 项</span></h3>
          <small>点击锁形图标保留活动。修改只应用于所选日期。</small>

          <div class="quick"><button :disabled="working" v-for="label in ['少走路','换室内','晚点出发']" :key="label" :aria-pressed="change===label" @click="change=label">{{label}}</button></div>
          <div><input ref="requestInput" placeholder="例如，午饭换一家" @keydown.enter.prevent="!$event.isComposing && change.trim() && !working && revise()" :disabled="working" aria-label="修改要求" v-model="change"><button class="secondary" :disabled="working||!change.trim()" @click="revise"><RefreshCcw/>预览调整</button></div>
          <section v-if="question" class="clarify" ref="clarification" tabindex="-1" aria-label="确认调整范围">
            <strong role="alert">{{question}}</strong>
            <small>原行程未改动。可直接修改上面的要求，或选一句再预览。</small>
            <div class="quick">
              <button v-for="option in replies" :key="option" @click="answer(option==='修改要求'?change:option)">{{option}}</button>
              <button @click="answer(change)">取消调整</button>
            </div>
          </section>
        </div>

        <details v-if="alternatives.length" class="nearby">
          <summary>还有哪些周边景点？</summary>
          <small>从{{baseName}}出发。加入必去后可核对条件并生成新行程，原行程保留。</small>
          <div class="trip-row" v-for="r in alternatives" :key="r.place.id">
            <a :href="mapLink(r.place,provider)" target="_blank" rel="noopener">{{r.place.name}} <ExternalLink/><small>{{r.place.category}} · 直线 {{r.km}} 公里 · {{r.out?(r.routed?'驾车':'估算')+'约 '+r.out:'建议游览 '+r.place.minutes}} 分钟</small><small v-if="r.note">{{r.note}}</small></a>
            <button class="textlink" :disabled="working" @click="addOuting(r.place.name)">加入必去</button>
          </div>
        </details>

        <details class="checks" v-if="!plan.city.demo">
          <summary>出发前核对</summary>
          <ul><li>核对景点入口、预约、票价与开放时段，夜游留意末班车。</li>
          <li>确认实际路况、步行距离和换乘时间，直线距离仅供参考。</li>
          <li>向餐厅确认营业时间、菜品和价格。</li>
          <li v-if="plan.days.length>1">确认房价、空房和入住时间，行程不会自动预订。</li></ul>
        </details>

        <small v-if="!plan.city.demo" class="credits"><a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a> · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener">地图纠错</a></small>
      </section>
      <aside class="result-side" aria-label="行程概览">
        <section class="map-overview" v-if="!plan.city.demo || trip.id.startsWith('sample-')">
          <h2><MapIcon/>当日路线 <span>D{{activeDay.day}} · {{activeCity.name}}</span></h2>
          <JourneyMap :day="activeDay" :city="activeCity" :hotel="hotel" :day-index="localIndex"
            :days="segment ? segment.stay.allocation.nights+1 : plan.days.length"
            :settings="segment ? {...trip.settings,destination:activeCity.name} : trip.settings" :active-key="activeKey" @select="selectStop"/>
          <div class="route-stats">
            <span><MapPin/>全程景点<b>{{count}} 个</b></span>
            <span><Clock/>总时长<b>{{plan.days.length}} 天</b></span>
            <span><Footprints/>段间步行<b>{{walk}}</b></span>
          </div>
        </section>
        <TripOverview :city="activeCity" v-if="stay" :key="plan.id" :stay="stay" :settings="trip.settings"
          :busy="working" :overall="segment ? plan.stay_plan : undefined" @edit="back"/>
        <section v-else class="allocation">
          <strong>全团预算 ¥{{trip.settings.budget}}</strong> · {{plan.cost?'日程估算 '+price(plan.cost):'费用待核实'}}
          <small v-if="plan.city.demo">历史虚构行程，时间及票价均为样例。</small>
          <button v-else class="budget-edit" :disabled="working" @click="back">调整预算</button>
        </section>
      </aside>
      <aside class="result-detail" aria-label="地点与住宿" ref="detailColumn">
        <StopSpotlight :active-key="activeKey" @select="selectStop($event,true)"/>
        <ResultStay v-if="stay" :key="plan.id+'-'+segment?.start_day" :city="activeCity" :stay="stay"
          :settings="trip.settings" :busy="working" :day="localIndex" :overall="segment ? plan.stay_plan : undefined" @select="chooseStay"/>
      </aside>
    </div>
  </section>
  <section v-else-if="!working && trip" class="notice" role="status">
    暂无可展示的行程。<button @click="back">修改出行条件</button>
  </section>
</template>

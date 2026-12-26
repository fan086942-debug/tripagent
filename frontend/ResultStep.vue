<script setup lang="ts">
import {Camera, Sunset, MoonStar} from 'lucide-vue-next'
import {ArrowRight, ArrowLeft, Lock, LockOpen, ChevronRight, Footprints, RefreshCcw, Check, ExternalLink} from 'lucide-vue-next'
import {mapLink} from './maps'
import MealStop from './MealStop.vue'
import TripOverview from './TripOverview.vue'
import JourneyMap from './JourneyMap.vue'
import {useJourney} from './useJourney'
const {activeCity,segment,localIndex,baseName, trip, plan, dayIndex, locks, change, question, working, activeDay, dayHeader, turnDay, evening, sky, cover, coverLoading, retryCover, stay, hotel, outing, alternatives, addOuting, current, draft, canSave, clock, price, toggle, show, selectVersion, revise, save, chooseStay}=useJourney()

import {computed,ref,watch} from 'vue'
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
const scenery=ref<HTMLElement>()
const direction=ref(0)
watch(dayIndex,(day,last)=>{direction.value=Math.sign(day-last)})
watch(scenery,(el,_,cleanup)=>{
  if(!el) return
  const layer=el
  const desktop=matchMedia('(min-width:911px) and (prefers-reduced-motion:no-preference)')
  let frame=0
  function scroll(){
    if(frame) return
    frame=requestAnimationFrame(()=>{
      frame=0
      layer.style.setProperty('--offset',Math.min(18,Math.max(0,scrollY*.08))+'px')
    })
  }
  function stop(){
    window.removeEventListener('scroll',scroll)
    cancelAnimationFrame(frame)
    frame=0
    layer.style.removeProperty('--offset')
  }
  function sync(){
    if(!desktop.matches) return stop()
    window.addEventListener('scroll',scroll,{passive:true})
    scroll()
  }
  desktop.addEventListener('change',sync)
  sync()
  cleanup(()=>{stop();desktop.removeEventListener('change',sync)})
})
watch([daily,activeDay],([root],_,cleanup)=>{
  if(!root || !('IntersectionObserver' in window) || matchMedia('(prefers-reduced-motion:reduce)').matches) return
  const observer=new IntersectionObserver(entries=>{
    for(const entry of entries) if(entry.isIntersecting){
      entry.target.classList.add('seen')
      observer.unobserve(entry.target)
    }
  })
  root.querySelectorAll('.stop').forEach(stop=>{
    stop.classList.add('observed')
    observer.observe(stop)
  })
  cleanup(()=>observer.disconnect())
},{flush:'post'})
function follow(event:Event){
  const key=(event.target as HTMLElement).closest<HTMLElement>('[data-map-key]')?.dataset.mapKey
  if(key) activeKey.value=key
}
function selectStop(key:string){
  activeKey.value=key
  daily.value?.querySelector<HTMLElement>('[data-map-key="'+CSS.escape(key)+'"]')?.scrollIntoView({block:'center'})
}
watch(activeDay,day=>{
  activeKey.value=day?.items[0]?.key || ''
  change.value=''
},{immediate:true})
watch([daily,activeKey],()=>{
  daily.value?.querySelectorAll<HTMLElement>('[data-map-key]').forEach(el=>{
    el.classList.toggle('on-map',el.dataset.mapKey===activeKey.value)
  })
},{flush:'post'})
function interval(start?:number|null,end?:number|null){
  return start==null?'':clock(start)+(end==null?'':' – '+clock(end))
}
</script>
<template>
<section v-if="plan && trip && activeDay && activeCity" class="result">
      <header class="trip-hero">
        <div ref="scenery" class="scenery" aria-hidden="true">
          <img v-if="cover" :key="cover.src" :src="cover.src" fetchpriority="high" referrerpolicy="no-referrer" alt="" :style="{objectPosition:cover.position || '50% 50%'}">
        </div>
        <div class="hero-copy">
          <small>{{segment ? '当日 · '+activeCity.name+' · ' : plan.city.region ? plan.city.region+' · ' : ''}}{{draft?'行程草稿':'已保存'}}</small>
          <h1 tabindex="-1">{{plan.segments?.map(s=>s.city.name).join(' → ') || plan.city.name}} · {{plan.days.length}} 日游</h1>
          <small v-if="trip.settings.origin || trip.settings.return_to">{{trip.settings.origin?'出发地 · '+trip.settings.origin:''}}　{{trip.settings.return_to?'返程地 · '+trip.settings.return_to:''}}</small>
          <div>{{plan.days[0].date.slice(5).replace('-',' / ')}} — {{plan.days.at(-1)?.date.slice(5).replace('-',' / ')}}　{{trip.settings.travelers}} 人同行</div>
        </div>
          <button v-if="canSave" class="primary" :disabled="working" @click="save"><Check/>{{plan.base?'确认调整':'保存行程'}}</button>
        <div v-if="!cover && !plan.city.demo" class="cover-status">
          <small v-if="coverLoading" role="status">正在寻找当地实景…</small>
          <button v-else @click="retryCover"><RefreshCcw/>重新查找当地实景</button>
        </div>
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
        <details class="checks" v-if="!plan.city.demo">
          <summary>出发前核对</summary>
          <ul><li>核对景点入口、预约、票价与开放时段，夜游留意末班车。</li>
          <li>确认实际路况、步行距离和换乘时间，直线距离仅供参考。</li>
          <li>向餐厅确认营业时间、菜品和价格。</li>
          <li v-if="plan.days.length>1">确认房价、空房和入住时间，行程不会自动预订。</li></ul>
        </details>
        <div class="travel-grid">
        <TripOverview :city="activeCity" v-if="stay" :key="plan.id+'-'+segment?.start_day" :stay="stay" :settings="trip.settings" :busy="working" :day="localIndex" :overall="segment ? plan.stay_plan : undefined" @select="chooseStay"/>
        <div v-else class="budget">
          <strong>全团预算 ¥{{trip.settings.budget}}</strong> · {{plan.cost?'日程估算 '+price(plan.cost):'费用待核实'}}
          <small v-if="plan.city.demo">历史虚构行程，时间及票价均为样例。</small>
        </div>
        <div class="daily" ref="daily" @click="follow" @focusin="follow">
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
          <div class="day-distance"><template v-if="outing">周边一日游 · 直线约 {{outing.km}} 公里</template><template v-else><Footprints/>段间步行 {{activeDay.items.some(i=>i.leg?.estimated===false)?'待核实':activeDay.walk+' km'}}</template></div>
        </header>
        <div :key="activeDay.date+plan.id" class="day-content" :class="{forward:direction>0,backward:direction<0}">
        <div v-if="segment" class="adjustment">
          <strong>{{activeCity.name}} · 第 {{localIndex+1}} / {{segment.days}} 天</strong>
          <template v-if="!localIndex && segment.transfer">
            <p>{{clock(segment.transfer.start)}} – {{clock(segment.transfer.end)}}　{{segment.transfer.from_city}} → {{segment.transfer.to_city}}</p>
            {{segment.transfer.mode}} · 约 {{segment.transfer.minutes}} 分钟 · 全团预留 ¥{{segment.transfer.cost}}
            <small>含接驳预留，需确认线路、班次和票价。</small>
          </template>
        </div>
        <div v-if="sky && (sky.sunset!=null || sky.rain!=null)" class="light-times">
          <Sunset/><span v-if="sky.sunset!=null">日出 {{clock(sky.sunrise)}} · 日落 {{clock(sky.sunset)}}</span>
          <a v-if="sky.rain!=null" href="https://open-meteo.com/" target="_blank" rel="noopener">最高降水概率 {{sky.rain}}% · Open-Meteo</a>
        </div>
        <p v-if="activeDay.adjustment" class="adjustment" role="status">{{activeDay.adjustment}}</p>
        <div data-map-key="hotel" v-if="hotel?.links[localIndex-1]" class="night-link">从{{hotel.name}}出发 · 距{{hotel.links[localIndex-1].next}}直线约 {{hotel.links[localIndex-1].out}} 公里</div>
        <h2 v-if="activeDay.summary" class="day-route">{{activeDay.summary}}</h2>
        <div v-if="outing" class="outbound">
          <strong>{{clock(activeDay.items[0].start-outing.out)}} 从{{baseName}}出发</strong>
          <small>去程约 {{outing.out}} 分钟 · 返程约 {{outing.back}} 分钟</small>
          <small>{{outing.transport ? outing.transport+' · '+outing.transport_note : outing.routed?'OSRM 驾车路线，不含实时路况。':'未取得可用道路路线，按直线距离预估，实际车程可能更长。'}}</small>
        </div>
        <section class="timeline">
          <div v-for="item in activeDay.items"  :key="item.key" :data-map-key="item.food?'lunch':item.key" :class="{changed:draft && plan.day===activeDay.day && plan.changes.some(c=>c.key===item.key)}">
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
            <template v-if="activeDay.segments && activeDay.lunch">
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
                <MealStop data-map-key="lunch" v-if="!k" :food="activeDay.lunch" title="午餐" :start="activeDay.lunch.start" :end="activeDay.lunch.end"/>
              </template>
            </template>
            </template>
          </div>
        </section>
        <div v-if="outing" class="outbound">
          <strong>{{clock(activeDay.items[0].end)}} 返程 · 预计 {{clock(activeDay.items[0].end+outing.back)}} 回到{{baseName}}</strong>
          <a v-if="activeDay.items[0].route_source" :href="activeDay.items[0].route_source" target="_blank" rel="noopener">景区参考 <ExternalLink/></a>
        </div>
        <MealStop data-map-key="dinner" v-if="activeDay.dinner" :food="hotel?.dinners?.[localIndex] || activeDay.dinner" title="晚餐" :start="activeDay.dinner.start" :end="activeDay.dinner.end"/>
        <aside data-map-key="evening" v-if="evening?.place" class="evening">
          <small><MoonStar/>{{evening.required?'夜游':'可选夜游'}} · {{clock(evening.start)}} – {{clock(evening.end)}}</small>
          <strong>{{evening.place.name}}</strong>
          <div>{{evening.activity}}</div>
          <small><template v-if="evening.continuation">原街区短线 · 无需换乘</template><template v-else>从{{evening.anchor}}附近步行单程约 {{evening.walk}} 分钟</template><span v-if="evening.home_km!=null"> · 距住处直线约 {{evening.home_km}} 公里</span></small>
        </aside>
        <p v-else-if="evening?.rest" class="night-rest"><MoonStar/>{{evening.rest}}</p>
        <div data-map-key="hotel" v-if="hotel && hotel.links[localIndex]" class="night-link">今晚住 · {{hotel.name}}<small>距{{hotel.links[localIndex].last}}直线约 {{hotel.links[localIndex].back}} 公里，次日从这里出发。</small></div>
        <div v-else-if="stay && dayIndex===plan.days.length-1 && stay.outgoing!=='待定'" class="night-link">返程 · {{stay.outgoing}}</div>
        </div>
        <details v-if="alternatives.length" class="nearby">
          <summary>还有哪些周边景点？</summary>
          <small>从{{baseName}}出发。加入必去后可核对条件并生成新行程，原行程保留。</small>
          <div class="trip-row" v-for="r in alternatives" :key="r.place.id">
            <a :href="mapLink(r.place,provider)" target="_blank" rel="noopener">{{r.place.name}} <ExternalLink/><small>{{r.place.category}} · 直线 {{r.km}} 公里 · {{r.out?(r.routed?'驾车':'估算')+'约 '+r.out:'建议游览 '+r.place.minutes}} 分钟</small><small v-if="r.note">{{r.note}}</small></a>
            <button class="textlink" :disabled="working" @click="addOuting(r.place.name)">加入必去</button>
          </div>
        </details>
        <div class="adjust" v-if="!draft && !plan.city.demo">
          <h3>调整第 {{dayIndex+1}} 天</h3><small>点击锁形图标保留活动。修改只应用于所选日期。</small>

          <div class="quick"><button :disabled="working" v-for="label in ['少走路','换室内','晚点出发']" :key="label" :aria-pressed="change===label" @click="change=label">{{label}}</button></div>
          <div><input ref="requestInput" :disabled="working" aria-label="修改要求" v-model="change"><button class="secondary" :disabled="working||!change.trim()" @click="revise"><RefreshCcw/>预览调整</button></div>
          <section v-if="question" class="clarify" ref="clarification" tabindex="-1" aria-label="确认调整范围">
            <strong role="alert">{{question}}</strong>
            <small>原行程未改动。可直接修改上面的要求，或选一句再预览。</small>
            <div class="quick">
              <button v-for="option in replies" :key="option" @click="answer(option==='修改要求'?change:option)">{{option}}</button>
              <button @click="answer(change)">取消调整</button>
            </div>
          </section>
        </div>
        <div v-if="plan.days.length>1" class="day-pager" role="group" aria-label="按天翻页">
          <button :disabled="dayIndex===0" @click="turnDay(dayIndex-1)"><ArrowLeft/>前一天</button>
          <span aria-live="polite">{{dayIndex+1}} / {{plan.days.length}}</span>
          <button :disabled="dayIndex===plan.days.length-1" @click="turnDay(dayIndex+1)">后一天<ArrowRight/></button>
        </div>
        <small v-if="!plan.city.demo" class="credits"><a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">© OpenStreetMap contributors</a> · <a href="https://www.openstreetmap.org/fixthemap" target="_blank" rel="noopener">地图纠错</a>
          <template v-if="cover"><br>封面 · <a :href="cover.source" target="_blank" rel="noopener">{{cover.title}}</a>
            <span v-if="cover.distance_km"> · 周边实景，距目的地直线约 {{cover.distance_km}} 公里</span>
            <span v-if="cover.taken"> · {{cover.taken}} 月拍摄</span>
            <span v-if="cover.author"> · {{cover.author}} · {{cover.license}} · 已裁切并叠加渐变</span>
          </template>
        </small>

        </div>
        <JourneyMap v-if="!plan.city.demo" :day="activeDay" :city="activeCity" :hotel="hotel"
           :day-index="localIndex" :days="segment ? segment.stay.allocation.nights+1 : plan.days.length" :settings="segment ? {...trip.settings,destination:activeCity.name} : trip.settings" :active-key="activeKey" @select="selectStop"/>
        </div>
    </section>
</template>

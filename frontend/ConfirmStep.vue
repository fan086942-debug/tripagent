<script setup lang="ts">
import {computed, nextTick, ref, watch} from 'vue'
import {
  ArrowLeft, ArrowRight, BedDouble, CalendarDays, Car, ChevronDown, Crosshair, ExternalLink,
  Footprints, Heart, MapPin, Mountain, MountainSnow, Search, SlidersHorizontal,
  Snowflake, Sprout, Sun, Users, Wallet, WandSparkles, Waves, WavesArrowDown
} from 'lucide-vue-next'
import MultiRoute from './MultiRoute.vue'
import ConditionRecap from './ConditionRecap.vue'
import {mapLink} from './maps'
import {useJourney} from './useJourney'
import './conditions.css'

const {
  multi, sideTrips, back, leaveRoute, preview, previewName, locating,
  changeDestination, choices, themeIcons, toggleTheme, form, corrections, checkPlaces, hasWishes,
  wishes, openWishes, replaceMust, modes, intakeReview, lodgings, minDate, refreshDate,
  transport, retry, generate, error, working
}=useJourney()

const city=ref(form.destination)
const destinationInput=ref<HTMLInputElement>()
const preferences=ref<HTMLDetailsElement>()
const counters=[
  {key:'days',label:'天数',unit:'天',icon:CalendarDays,limit:15},
  {key:'travelers',label:'人数',unit:'人',icon:Users,limit:12}
] as const
const themeLabels:Record<string,string>={自然:'自然风光',文化:'历史文化',美食:'美食',摄影:'摄影打卡'}
const landscapes=[
  ['雪山',MountainSnow],['湖泊',Waves],['瀑布',WavesArrowDown],
  ['草原',Sprout],['冰川',Snowflake],['峡谷',Mountain]
] as const
const sameCity=computed(()=>city.value.trim()===form.destination)
const fareTooHigh=computed(()=>!!form.budget && !!form.fare && form.fare>form.budget)
const correctionCount=computed(()=>Object.keys(corrections.value).length)
const initialWishes=openWishes.value || checkPlaces.value || !!correctionCount.value
const initialTransport=fareTooHigh.value
const transportText=computed(()=>form.arrival===form.departure ? form.arrival : form.arrival+' / '+form.departure)
const preferenceCount=computed(()=>[form.pace!=='适中', form.days>1 && (form.stay!=='智能推荐'||!!form.nightly),
  hasWishes.value, transportText.value!=='待定'||form.mobility!=='智能推荐'||!!form.fare].filter(Boolean).length)

watch(()=>form.destination, name=>{city.value=name})
watch(form,()=>{if(!working.value){retry.value=null;error.value=''}}, {flush:'sync'})
watch([checkPlaces,correctionCount], ([check,count])=>{if(check||count) revealWishes()},{flush:'post'})
watch(fareTooHigh, over=>{
  if(over && preferences.value && transport.value) preferences.value.open=transport.value.open=true
},{flush:'post'})

async function verifyCity(value=city.value){
  city.value=value.trim()
  await nextTick()
  if(!destinationInput.value?.reportValidity()) return false
  if(!await changeDestination(city.value)) return false
  city.value=form.destination
  return true
}
function updateCount(key:'days'|'travelers', value:number){
  form[key]=value
  if(key==='travelers' && value>=1 && value<=12) form.rooms=Math.ceil(value/2)
}
function pickLandscape(value:string){
  if(!form.themes.includes('自然')) toggleTheme('自然')
  form.landscape=form.landscape===value?'':value
}
function revealWishes(){
  if(preferences.value) preferences.value.open=true
  if(wishes.value){
    wishes.value.open=true
    wishes.value.scrollIntoView({block:'nearest'})
  }
}
function revealInvalid(event:Event){
  let section=(event.target as HTMLElement).closest('details')
  while(section){
    section.open=true
    section=section.parentElement?.closest('details') || null
  }
}
async function submit(){
  if(working.value) return
  if(!multi.value && !sameCity.value && !await verifyCity()) return
  if(checkPlaces.value) return revealWishes()
  generate()
}
</script>

<template>
  <form class="conditions" @submit.prevent="submit" @invalid.capture="revealInvalid">
    <div v-if="intakeReview.notes?.length || intakeReview.mode==='模型辅助'" class="notice" role="note">
      <span v-if="intakeReview.mode==='模型辅助'">模型辅助提取了出行条件，请核对下方信息。</span>
      <p v-for="note in intakeReview.notes" :key="note">{{note}}</p>
    </div>

    <div class="condition-column">
      <section v-if="multi" class="condition-card">
        <MultiRoute :form="form" :side-trips="sideTrips"/>
        <button type="button" class="condition-link" @click="leaveRoute">重新输入路线</button>
      </section>
      <div class="condition-card condition-basics" :class="{'route-basics':multi}">
        <section v-if="!multi" class="destination-card">
          <div class="destination-editor">
            <label for="condition-city"><i><MapPin/></i>目的地 <em>*</em></label>
            <div class="city-search" role="group" aria-label="目的地核对">
              <Search/>
              <input id="condition-city" v-model="city" aria-label="目的地" required minlength="2" maxlength="100" pattern=".*\S.*\S.*"
                ref="destinationInput" placeholder="输入城市或地区，如：大理" @keydown.enter="!$event.isComposing && ($event.preventDefault(), verifyCity())" @input="retry=null; error=''">
              <button type="button" @click="verifyCity()"><Crosshair/>核对</button>
            </div>
            <div class="city-status" aria-live="polite">
              <template v-if="sameCity && previewName">
                <span v-if="locating">正在核对地名…</span>
                <a v-else-if="preview" :href="mapLink(preview)" target="_blank" rel="noopener" aria-label="在地图上核对目的地">
                  {{preview.region || preview.name}}<ExternalLink/>
                </a>
                <span v-else class="city-warning">暂未定位，请核对地名或补充地区</span>
              </template>
              <span v-else-if="!sameCity">待核对</span>
              <span v-if="form.origin">从{{form.origin}}出发</span>
              <span v-if="form.return_to">返回{{form.return_to}}</span>
            </div>
          </div>
        </section>
        <section class="condition-date">
          <label for="start-date"><i><CalendarDays/></i>出发日期 <em>*</em></label>
          <input id="start-date" type="date" required :min="minDate" @focus="refreshDate" v-model="form.start" @input="intakeReview.confirm_dates=false">
          <span v-if="form.start && intakeReview.confirm_dates">按北京时间推算，请确认日期。</span>
        </section>
        <div class="condition-counters">
          <section v-for="counter in counters" :key="counter.key">
            <label :for="'condition-'+counter.key"><i><component :is="counter.icon"/></i>{{counter.label}} <em>*</em></label>
            <output v-if="multi && counter.key==='days'" id="condition-days" class="total-days">共 {{form.days}} 天</output>
            <div class="counter-row" v-else>
              <div class="counter-value">
                <input :id="'condition-'+counter.key" type="number" inputmode="numeric" required min="1" :max="counter.limit" v-model.number="form[counter.key]"
                  :aria-label="counter.key==='days'?'旅行天数':'同行人数'" @change="updateCount(counter.key,form[counter.key])">
                {{counter.unit}}
              </div>
            </div>
          </section>
          <section class="condition-budget">
            <label for="budget"><i><Wallet/></i>全团预算 <em>*</em></label>
            <div class="budget-input">¥ <input id="budget" type="number" inputmode="numeric" required min="1" max="1000000" placeholder="输入总金额" v-model.number="form.budget"></div>
          </section>
        </div>
      </div>

      <section class="condition-card condition-interests">
        <div class="condition-row">
          <h2><i><Heart/></i>兴趣标签</h2>
          <span>已选 {{form.themes.length}} / {{choices.length}}</span>
        </div>
        <div class="theme-buttons">
          <button type="button" v-for="(tag,index) in choices" :key="tag" :data-theme="tag" :aria-pressed="form.themes.includes(tag)" @click="toggleTheme(tag)">
            <component :is="themeIcons[index]"/>{{themeLabels[tag] || tag}}
          </button>
        </div>
        <h3>自然景观 <span>单选，再点一次取消</span></h3>
        <div class="landscape-buttons">
          <button type="button" v-for="[name,icon] in landscapes" :key="name" :aria-pressed="form.landscape===name" @click="pickLandscape(name)">
            <component :is="icon"/>{{name}}
          </button>
        </div>
      </section>
      <details class="condition-card condition-preferences" ref="preferences" :open="initialWishes || initialTransport">
        <summary>
          <span class="pref-heading"><i><SlidersHorizontal/></i>更多偏好 <span v-if="preferenceCount">已选 {{preferenceCount}} 项</span><ChevronDown/></span>
          <span class="pref-preview">
            <span><Sun/>节奏 {{form.pace}}</span>
            <span v-if="form.days>1"><BedDouble/>住宿 {{form.stay}}</span>
            <span v-if="hasWishes"><Footprints/>地点与步行</span>
            <span v-else><Car/>{{form.mobility==='智能推荐'?'交通 '+transportText:form.mobility}}</span>
          </span>
        </summary>
        <div class="preference-body">
          <h3>旅行节奏</h3>
          <div class="pace-options">
            <button type="button" v-for="p in ['慢游','适中','充实']" :key="p" :aria-pressed="form.pace===p" @click="form.pace=p">{{p}}</button>
          </div>
          <details ref="wishes" :open="initialWishes">
            <summary>地点与步行偏好<small>{{hasWishes?'已填写':'选填'}}</small><ChevronDown/></summary>
            <div v-if="checkPlaces" class="notice" role="alert">目的地已更换，还要保留之前的必去和避开地点吗？
              <div class="pace-options"><button type="button" @click="checkPlaces=false">保留地点</button>
              <button type="button" @click="form.must=form.avoid='';checkPlaces=false;corrections={}">清空地点</button></div>
            </div>
            <small v-if="multi">可写成「成都：杜甫草堂、重庆：洪崖洞」，分别指定城市。</small>
            <label>必去地点<input v-model="form.must" @input="corrections={}" placeholder="多个地点用顿号分隔"></label>
            <div v-for="(names,original) in corrections" :key="original">
              <small>「{{original}}」是否指下面的景点？也可以保留原名继续。</small>
              <div class="pace-options"><button type="button" v-for="name in names" :key="name" @click="replaceMust(String(original),name)">{{name}}</button></div>
            </div>
            <div class="fields">
              <label>避开地点<input v-model="form.avoid" placeholder="地点或关键词"></label>
              <label>每日步行上限（公里）<input type="number" min="0" max="40" step=".1" v-model.number="form.walk_limit" placeholder="不限"></label>
            </div>
          </details>
          <details ref="transport" :open="initialTransport">
            <summary>往返交通与当地出行<small>{{transportText}}{{form.fare ? ' · ¥'+form.fare : ''}}</small><ChevronDown/></summary>
            <div class="fields">
              <label>去程<select id="arrival" v-model="form.arrival"><option v-for="m in modes" :key="m">{{m}}</option></select></label>
              <label>返程<select id="departure" v-model="form.departure"><option v-for="m in modes" :key="m">{{m}}</option></select></label>
            </div>
            <div class="fields">
              <label>当地出行<select id="mobility" v-model="form.mobility"><option>智能推荐</option><option value="公共交通">地铁 / 公交</option><option>打车</option><option>自驾</option></select></label>
              <label>预留往返交通（元）<input type="number" min="0" :max="form.budget || 1000000" placeholder="留空则另计" v-model.number="form.fare"></label>
            </div>
            <span v-if="fareTooHigh" role="alert">往返交通预留不能超过全团预算。</span>
          </details>
          <details v-if="form.days>1">
            <summary>住宿偏好<small>{{form.days-1}} 晚 · {{form.stay}}{{form.stay!=='已安排' && form.nightly ? ' · ¥'+form.nightly+'/晚' : ''}}</small><ChevronDown/></summary>
            <div class="fields">
              <label>住宿类型<select id="stay" v-model="form.stay"><option v-for="s in lodgings" :key="s">{{s}}</option></select></label>
              <label v-if="form.stay!=='已安排'">房间数<input type="number" inputmode="numeric" required min="1" :max="form.travelers" v-model.number="form.rooms"></label>
            </div>
            <label v-if="form.stay!=='已安排'">每间每晚上限（元）<input type="number" min="1" max="1000000" placeholder="留空按总预算分配" v-model.number="form.nightly"></label>
          </details>
        </div>
      </details>
    </div>
    <ConditionRecap :city="city.trim()"/>
    <section class="condition-submit">
      <button type="submit" class="primary" :disabled="working"><WandSparkles/>{{checkPlaces?'核对旧地点':correctionCount?'保留原名并生成':'生成行程'}}<ArrowRight/></button>
      <div class="condition-footer">
        <button type="button" @click="back"><ArrowLeft/>返回上一步</button>
        <span><template v-if="multi">含城际交通 · </template>{{form.fare?'已预留往返交通费':'往返交通费另计'}}{{form.days>1 && form.stay==='已安排'?' · 住宿费另计':''}}</span>
      </div>
    </section>
  </form>
</template>

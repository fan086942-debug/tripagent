<script setup lang="ts">
import {MapPin} from 'lucide-vue-next'
import {Compass, ArrowLeft, X, History, Plus, ChevronRight, ExternalLink} from 'lucide-vue-next'
import {mapLink} from './maps'
import {computed} from 'vue'
import JourneySky from './JourneySky.vue'
import MatchesStep from './MatchesStep.vue'
import {provideJourney} from './useJourney'
const props=defineProps<{username:string}>()
defineEmits<{logout:[]}>()
const {multi,routeTitle,leaveRoute,form, step, matches, confirmRegion, screen, returning, back, explore, history, panel, detail, drawer, working, jobId, retry, preview, locating, previewName, cover, coverLoading, stages, stage, progress, phase, clock, price, retryJob, cancel, deleting, deleteError, removeTrip, openHistory, restore, reset, error, region, message}=provideJourney(props.username)

const milestone=computed(()=>{
  const text=progress.value
  if(/安排|组合|预算|住宿/.test(text)) return 3
  if(/车程|交通|路程|换乘/.test(text)) return 2
  if(/景点|筛选|周边|时段/.test(text)) return 1
  return /定位|准备|需求|目的地/.test(text)?0:-1
})
</script>
<template>
<div class="journey" :class="{landing:step==='start'&&!matches.length,route:step==='result', planning:step!=='result' && (step!=='start'||matches.length)}">
  <nav>
    <button class="brand" @click="reset" :disabled="working"><Compass/>TripAgent</button>
    <button :disabled="working" @click="openHistory"><History/>我的旅行</button>
    <button v-if="step==='result'" :disabled="working" @click="reset"><Plus/>新行程</button>
    <button v-if="username" @click="$emit('logout')" :disabled="working">退出</button>
  </nav>
  <main class="workspace" :data-screen="screen" :class="{returning}">
    <div class="wayfinding" v-if="step!=='start'||matches.length">
      <button class="back" @click="back" :disabled="working"><ArrowLeft/>{{step==='result'?'修改出行条件':'上一步'}}</button>
      <ol v-if="stage>=0 && stage<stages.length && !matches.length" aria-label="规划进度">
        <li v-for="(label,i) in stages" :key="label" :aria-current="i===stage?'step':undefined" :class="{passed:i<stage}">{{label}}</li>
      </ol>
    </div>

    <div v-if="working" class="status" role="status" aria-live="polite">
      <ol v-if="phase>=0 && !error" class="phases" :class="{searching:milestone<0}">
        <li v-for="(label,n) in ['理解需求','筛选地点','估算交通','安排行程']" :key="label"
          :class="{reached:n<=milestone}" :aria-current="n===milestone?'step':undefined">{{label}}</li>
      </ol>
      <span>{{progress||'正在处理'}}</span><button v-if="jobId" @click="cancel">取消</button>
    </div>
    <div v-if="error||message" class="notice" :class="{bad:error}" role="alert">{{error||message}}
      <button v-if="retry" @click="retryJob">重试</button>
    </div>
    <fieldset :disabled="working" v-if="step!=='result'" :key="screen" class="scene">
      <header v-if="stage>=0 && !matches.length" class="vista" :class="{compact:stage>0}">
        <img v-if="cover" :key="cover.src" :src="cover.src" alt="" referrerpolicy="no-referrer" :style="{objectPosition:cover.position || 'center'}">
        <div class="location">
          <a v-if="preview" :href="mapLink(preview)" target="_blank" rel="noopener" aria-label="在地图上核对目的地"><MapPin/>{{preview.region || preview.name}}<ExternalLink/></a>
          <span v-else><MapPin/>{{locating?'正在定位…':confirmRegion?'待选城市':'目的地'}}</span>
          <strong>{{routeTitle || '待确定'}}</strong>
        </div>
        <button type="button" v-if="multi" class="switch-city" @click="leaveRoute">重新输入</button>
        <button type="button" v-else-if="stage>0" class="switch-city"  @click="explore(region)">更换目的地</button>
      </header>
      <div class="caption" v-if="stage>=0 && !matches.length">
        <a v-if="cover" :href="cover.source" target="_blank" rel="noopener" :title="cover.title">
          <span v-if="cover.distance_km">周边 · 距目的地约 {{cover.distance_km}} 公里 · </span>
          {{cover.taken ? cover.taken+' 月实拍' : '实景'}} · {{cover.author ? cover.author+' · '+cover.license : cover.title}} <ExternalLink/>
        </a>
        <span v-else-if="coverLoading">正在寻找当地风景…</span>
        <span v-else-if="preview">暂未找到合适的实景照，可点地区查看地图</span>
        <span v-else-if="previewName && !locating">暂未定位，请核对地名或补充所在地区</span>
      </div>
      <MatchesStep v-if="matches.length"/>
      <RouterView v-else/>
    </fieldset>
    <RouterView v-else/>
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
          <button class="history" :disabled="working" @click="restore(row.id)"><span>{{row.settings.stops?.map(s=>s.city).join(' → ') || row.settings.destination}} · {{row.settings.days}} 天<small>{{row.settings.start}} · {{row.active?'已保存':'草稿'}}</small></span><ChevronRight/></button>
          <button class="danger" :disabled="working" @click="deleting=row.id;deleteError=''">删除</button>
        </template>
        <div v-else class="removal">
          <strong>删除 {{row.settings.start}} 的{{row.settings.stops?.map(s=>s.city).join(' → ') || row.settings.destination}}行程？</strong>
          <small>所有草稿和保存的版本都会删除，无法恢复。</small>
          <p v-if="deleteError" role="alert">{{deleteError}}</p>
          <div class="actions"><button :disabled="working" @click="deleting=''">取消</button><button class="danger" :disabled="working" @click="removeTrip(row.id)">确认删除</button></div>
        </div>
      </div>
    </template>
    <template v-if="drawer==='活动详情' && detail">
      <h3>{{detail.place.name}}</h3>
      <p>{{clock(detail.start)}} – {{clock(detail.end)}} · {{detail.reason}}</p>
      <p v-if="detail.interest">{{detail.interest}}。仅用于参考线上关注度，现场客流未知。</p>
      <p>开放时间 · {{detail.place.opening?.map(clock).join(' – ')||detail.place.opening_note||'待核实'}}</p>
      <a v-if="detail.place.hours_url" :href="detail.place.hours_url" target="_blank" rel="noopener">核对开放时间 <ExternalLink/></a>
      <p>单人费用 · {{price(detail.place.price)}}</p>
      <p>{{detail.place.source}} · {{detail.place.updated||'更新时间未知'}}</p>
      <a v-if="detail.place.source_url" :href="detail.place.source_url" target="_blank" rel="noopener">查看来源 <ExternalLink/></a>
    </template>
    <template v-if="drawer==='交通安排' && detail?.leg"><p>前往 {{detail.place.name}} · {{detail.leg.minutes}} 分钟</p><p>{{detail.leg.source}}</p><p>每人费用 · {{price(detail.leg.price)}}</p></template>
  </section>
</dialog>
</template>

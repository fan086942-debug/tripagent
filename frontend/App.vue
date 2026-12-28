<script setup lang="ts">
import {ArrowLeft, X, History, Plus, ChevronRight, ExternalLink, Check, LogOut, Search, LoaderCircle} from 'lucide-vue-next'
import {computed,ref,watch} from 'vue'
import MatchesStep from './MatchesStep.vue'
import TripMark from './TripMark.vue'
import JourneyWait from './JourneyWait.vue'
import FirstPhoto from './FirstPhoto.vue'
import './journey-header.css'
import {provideJourney} from './useJourney'
const props=defineProps<{username:string}>()
defineEmits<{logout:[]}>()
const {trip,form,step,matches,screen,back,history,panel,detail,drawer,working,jobId,retry,
  progress,phase,clock,price,retryJob,cancel,deleting,deleteError,removeTrip,openHistory,
  restore,reset,error,message}=provideJourney(props.username)
const landing=computed(()=>screen.value==='start')
const planning=computed(()=>screen.value==='confirm')
const generating=computed(()=>working.value && (phase.value>=0 || !!jobId.value))
const historySearch=ref('')
const journeys=computed(()=>history.value.filter(({settings:s})=>
  [s.destination,s.start,...(s.stops||[]).map(stop=>stop.city)].some(t=>t?.toLowerCase().includes(historySearch.value.trim().toLowerCase()))))
const elapsed=ref(0)
watch(generating,(active,_,cleanup)=>{
  elapsed.value=0
  if(!active) return
  const start=Date.now()
  const timer=window.setInterval(()=>{elapsed.value=Math.floor((Date.now()-start)/1000)},1000)
  cleanup(()=>window.clearInterval(timer))
})
</script>
<template>
<div class="journey" :class="{landing,route:screen==='result',planning}">
  <main class="workspace" :data-screen="screen">
    <header class="tools" :inert="generating">
      <TripMark/>
      <button v-if="!landing" class="back" @click="back" :disabled="working"><ArrowLeft/>{{step==='result'?(trip?.id.startsWith('sample-')?'返回首页':'修改出行条件'):'上一步'}}</button>


      <button v-if="step==='result'" :disabled="working" @click="reset"><Plus/>新行程</button>
      <button class="my-trips" :disabled="working" @click="openHistory"><History/>我的旅行</button>
      <span v-if="username" class="traveller">{{username}}</span>
      <button v-if="username" :disabled="working" @click="$emit('logout')" aria-label="退出登录" title="退出登录"><LogOut/></button>
    </header>
    <div v-if="planning" class="planning-title">
      <h1 tabindex="-1">定制你的旅程</h1>
      <ol class="steps" aria-label="规划进度">
        <li><i><Check/></i>旅行想法</li><li aria-current="step"><i>2</i>出行条件</li><li><i>3</i>每日行程</li>
      </ol>
    </div>
    <JourneyWait v-if="generating" :destination="form.stops.length ? form.stops.map(s=>s.city).join(' → ') : form.destination"
      :days="form.days" :people="form.travelers" :phase="phase" :progress="progress" :elapsed="elapsed"
      :error="error" :can-cancel="!!jobId" :revising="step==='result'" @cancel="cancel"/>
    <div v-else-if="working" class="pending" role="status"><div class="progress-card">
      <LoaderCircle class="spinner"/><strong>{{progress||'正在处理…'}}</strong>
    </div></div>
    <div v-else-if="error||message" class="notice feedback" :class="{bad:error}" role="alert">
      {{error||message}}
      <button v-if="retry" @click="retryJob">重试</button>
      <button aria-label="关闭消息" @click="error=message=''"><X/></button>
    </div>
    <fieldset :disabled="working" v-if="step!=='result'" :key="screen" class="scene">
      <MatchesStep v-if="matches.length"/>
      <RouterView v-else/>
    </fieldset>
    <RouterView v-else/>
  </main>
</div>
<dialog ref="panel" @close="historySearch=''" @click.self="panel?.close()">
  <section>
    <div class="headline"><h2>{{drawer}}</h2><button aria-label="关闭" @click="panel?.close()"><X/></button></div>
    <template v-if="drawer==='我的旅行'">
      <p v-if="!history.length">生成第一份行程后，可以在这里找回草稿和保存的版本。</p>
      <label v-if="history.length>3" class="history-search"><Search/><input v-model="historySearch" placeholder="搜索目的地或日期" type="search" aria-label="搜索旅行"></label>
      <p v-if="history.length && !journeys.length">没有匹配的行程，换个城市或日期试试。</p>
      <div class="trip-row" v-for="row in journeys" :key="row.id">
        <template v-if="deleting!==row.id">
          <button class="history" :disabled="working" @click="restore(row.id)"><span class="history-date"><b>{{row.settings.start?.slice(8)}}</b>{{row.settings.start?.slice(5,7)}} 月</span><span>{{row.settings.stops?.map(s=>s.city).join(' → ') || row.settings.destination}} · {{row.settings.days}} 天<small>{{row.settings.start}} · {{row.settings.travelers}} 人 · {{row.active?'已保存':'草稿'}}</small></span><ChevronRight/></button>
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
      <FirstPhoto v-if="trip?.id.startsWith('sample-')" :key="detail.place.id"
        :place="detail.place" demo :label="detail.place.name" class="case-detail-photo"/>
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

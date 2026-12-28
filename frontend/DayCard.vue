<script setup lang="ts">
import {computed} from 'vue'
import {ChevronRight, Clock, Footprints, Lock, LockOpen, Route, Ticket, SlidersHorizontal} from 'lucide-vue-next'
import {useJourney} from './useJourney'
import FirstPhoto from './FirstPhoto.vue'
import type {Day,Item,Segment} from './types'

const props=defineProps<{day:Day; segment?:Segment; selectedKey:string; expanded:boolean}>()
defineEmits<{select:[key?:string]; preview:[key:string]; expand:[]; adjust:[]}>()
const {plan,draft,dayIndex,locks,toggle,clock,show,working}=useJourney()
const stops=computed(()=>props.day.items.filter(item=>!item.food))
const first=computed(()=>stops.value.find(item=>!item.flexible))
const selected=computed(()=>dayIndex.value+1===props.day.day)
const city=computed(()=>props.segment?.city || plan.value?.city)
const date=computed(()=>new Date(props.day.date+'T00:00:00').toLocaleDateString('zh-CN',{
  month:'long',day:'numeric',weekday:'short'
}).replace('周',' 周'))
function ticket(item:Item) {
  const range=item.place.price
  if(!range?.length) return '待核实'
  const [low,high]=range
  if(!high && !low) return '免费'
  return high && high!==low ? '¥'+low+'–'+high : '¥'+low
}
function duration(item:Item){
  const minutes=item.end-item.start
  return minutes%30===0 ? minutes/60+' 小时' : minutes+' 分钟'
}
</script>

<template>
  <article class="day-card" :class="{selected}" :data-day="day.day">
    <header class="card-top" :class="{'day-header':selected}">
      <button class="select-day" :aria-label="'第 '+day.day+' 天'" :aria-pressed="selected" @click="$emit('select')">
        <b>D{{day.day}}</b><time :datetime="day.date">{{date}}</time>
        <span v-if="segment">{{city?.name}}</span>
      </button>
      <span class="day-distance" v-if="day.outing"><Route/>直线 {{day.outing.km}} km</span>
      <span class="day-distance" v-else><Footprints/>段间步行 {{day.items.some(i=>i.leg?.estimated===false)?'待核实':day.walk+' km'}}</span>
    </header>
    <div class="day-toolbar">
      <span v-if="day.summary" class="day-route" :title="day.summary">{{day.summary}}</span>
      <div class="card-actions">
        <button :aria-expanded="expanded" @click="$emit('expand')" :aria-label="'第 '+day.day+' 天交通、餐饮与游览详情'">
          当天详情 <ChevronRight/>
        </button>
        <button v-if="!draft && !plan?.city.demo" :disabled="working" @click="$emit('adjust')" :aria-label="'调整第 '+day.day+' 天'">
          <SlidersHorizontal/>调整
        </button>
      </div>
    </div>
    <p v-if="segment?.transfer && segment.start_day===day.day" class="transfer-note">
      {{clock(segment.transfer.start)}} – {{clock(segment.transfer.end)}}　{{segment.transfer.from_city}} → {{segment.transfer.to_city}}
      · {{segment.transfer.mode}}约 {{segment.transfer.minutes}} 分钟 · 全团预留 ¥{{segment.transfer.cost}}
      <small>含接驳预留，需确认线路、班次和票价。</small>
    </p>
    <p v-if="day.adjustment" role="status" class="day-warning">{{day.adjustment}}</p>
    <div v-if="stops.length" class="day-brief">
      <div class="timeline">
        <div v-for="item in stops" :key="item.key" :data-map-key="item.key" class="stop"
          :class="{'first-stop':item===first,'on-map':selected && selectedKey===item.key, changed:draft && plan?.day===day.day && plan.changes.some(c=>c.key===item.key)}">
          <button class="stop-time" :aria-pressed="selected && selectedKey===item.key"
            :aria-label="'定位到'+item.place.name" @click="$emit('preview',item.key)">
            <time>{{clock(item.start)}}</time><time>{{clock(item.end)}}</time><i/>
          </button>
          <div class="stop-preview" v-if="item===first || (city?.demo && !item.flexible)">
            <FirstPhoto :place="item.place" :country="city?.country_code" :demo="city?.demo" :date="day.date" thumbnail/>
            <button :aria-label="'预览'+item.place.name" @click="$emit('preview',item.key)"/>
          </div>
          <button class="place" @click="$emit('select',item.key);show('活动详情',item)">
            <strong>{{item.flexible?'弹性时间':item.place.name}}</strong>
            <span class="duration"><Clock/>{{duration(item)}}</span>
            <span class="ticket" v-if="!item.flexible && item.place.price?.length"><Ticket/>{{ticket(item)}}</span>
            <span v-else-if="item.photo" class="ticket">{{item.photo.label}}</span>
            <ChevronRight class="see-more"/>
          </button>
          <button v-if="!draft && !plan?.city.demo" class="lock" :class="{locked:locks.includes(item.key)}"
            :disabled="working" @click="$emit('select',item.key);toggle(locks,item.key)"
            :aria-label="(locks.includes(item.key)?'解锁':'锁定')+item.place.name">
            <Lock v-if="locks.includes(item.key)"/><LockOpen v-else/>
          </button>
        </div>
      </div>
    </div>
    <p v-else class="day-warning" role="status">当天暂无景点安排</p>
    <slot/>
  </article>
</template>

<script setup lang="ts">
import {computed} from 'vue'
import {ArrowRight, Camera, ChevronLeft, ChevronRight, Clock, MapPin, Ticket} from 'lucide-vue-next'
import {useJourney} from './useJourney'
import FirstPhoto from './FirstPhoto.vue'

const props=defineProps<{activeKey:string}>()
defineEmits<{select:[key:string]}>()
const {activeDay,activeCity,localIndex,hotel,evening,clock,show,price}=useJourney()
const stops=computed(()=>activeDay.value?.items.filter(item=>!item.food && !item.flexible) || [])
const index=computed(()=>stops.value.findIndex(item=>item.key===props.activeKey))
const stop=computed(()=>stops.value[index.value])
const other=computed(()=>{
  const day=activeDay.value
  const dinner=hotel.value?.dinners?.[localIndex.value] || day?.dinner
  const lunch=day?.items.find(item=>item.food)?.food || day?.lunch
  switch(props.activeKey){
    case 'hotel': return ['住宿',hotel.value?.name]
    case 'evening': return ['夜游',evening.value?.place?.name,evening.value?.activity]
    case 'lunch': return ['午餐',lunch?.area,lunch?.dishes]
    case 'dinner': return ['晚餐',dinner?.area,dinner?.dishes]
    default: return ['当天安排',day?.summary,day?.items.find(item=>item.key===props.activeKey)?.activity]
  }
})
</script>

<template>
  <section v-if="activeDay && activeCity" class="spotlight" aria-label="当前地点">
    <div v-if="stop" :key="activeDay.date+'-'+stop.key+'-'+stop.place.id" class="spotlight-place">
      <div class="spotlight-cover">
        <FirstPhoto :place="stop.place" :demo="activeCity.demo" :country="activeCity.country_code"
          :date="index===0?activeDay.date:undefined" :label="'D'+activeDay.day+' · 第 '+(index+1)+' 站'"/>
        <h2 aria-live="polite">{{stop.place.name}}</h2>
      </div>
      <div class="spotlight-body">
        <div class="spotlight-meta">
          <span><MapPin/>{{activeCity.name}}</span>
          <span><Clock/>{{clock(stop.start)}} – {{clock(stop.end)}}</span>
          <span v-if="stop.place.category && stop.place.category!=='景点'">{{stop.place.category}}</span>
        </div>
        <p v-if="stop.activity || stop.reason">{{stop.activity || stop.reason}}</p>
        <aside v-if="stop.photo" class="spotlight-tip">
          <b><Camera/>{{stop.photo.label}} · {{clock(stop.photo.start)}} – {{clock(stop.photo.end)}}</b>
          {{stop.photo.tip}}
        </aside>
        <small v-else-if="stop.timing">{{stop.timing}}</small>
        <div class="open-time"><Clock/>开放时间 <span>{{stop.place.opening?.map(clock).join(' – ') || stop.place.opening_note || '待核实'}}</span></div>
        <div class="spotlight-cost"><Ticket/>单人费用 <span>{{price(stop.place.price)}}</span></div>
      </div>
    </div>
    <div v-else class="spotlight-other" aria-live="polite">
      <small>D{{activeDay.day}} · {{other[0]}}</small>
      <h2>{{other[1] || activeCity.name}}</h2>
      <p v-if="other[2]">{{other[2]}}</p>
    </div>
    <div class="spotlight-actions" v-if="stops.length">
      <button v-if="stop" @click="show('活动详情',stop)">查看景点详情 <ArrowRight/></button>
      <button v-else @click="$emit('select',stops[0].key)">回到第一站 <ArrowRight/></button>
      <template v-if="stops.length>1 && stop">
        <button aria-label="上一站" :disabled="index===0" @click="$emit('select',stops[index-1].key)"><ChevronLeft/></button>
        <button aria-label="下一站" :disabled="index===stops.length-1" @click="$emit('select',stops[index+1].key)"><ChevronRight/></button>
      </template>
    </div>
  </section>
</template>

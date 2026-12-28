<script setup lang="ts">
import {computed, ref} from 'vue'
import {PopoverClose, PopoverContent, PopoverPortal, PopoverRoot, PopoverTrigger} from 'reka-ui'
import {BedDouble, CalendarDays, CircleHelp, ExternalLink, Heart, MapPin, Sparkles, Users, Wallet, X} from 'lucide-vue-next'
import {useJourney} from './useJourney'

const props=defineProps<{city:string}>()
const {form, multi, routeTitle, preview, intro}=useJourney()
const destination=computed(()=>multi.value?routeTitle.value:props.city)

// Exact matches only. A country suffix from disambiguation takes precedence over a bare name.
const scenes=[
  [/^(?:四川省?)?成都$|^Chengdu$/i,'CN','chengdu-photo.jpg','成都 · 安顺廊桥'],
  [/^(?:日本)?东京都?$|^Tokyo$/i,'JP','tokyo-photo.jpg','东京 · 东京塔'],
  [/^北京$|^Beijing$/i,'CN','palace-snow.webp','北京 · 故宫'],
  [/^上海$|^Shanghai$/i,'CN','lujiazui-night.webp','上海 · 陆家嘴'],
  [/^(?:广东省?)?深圳$|^Shenzhen$/i,'CN','futian-dusk.webp','深圳 · 福田'],
  [/^香港(?:特别行政区)?$|^Hong Kong$/i,'HK','hong-kong.jpg','香港 · 维多利亚港'],
  [/^(?:法国)?巴黎$|^Paris$/i,'FR','paris-photo.jpg','巴黎 · 埃菲尔铁塔'],
  [/^(?:山西省?)?太原$/,'CN','taiyuan-night.jpg','太原夜景'],
  [/^(?:山西省?)?大同$/,'CN','datong-wall.jpg','大同 · 古城墙'],
  [/^华山(?:景区)?$/,'CN','huashan-winter.jpg','华山雪景'],
  [/^禾木村?$/,'CN','altay-winter.jpg','禾木村'],
  [/^喀纳斯(?:湖|景区)?$/,'CN','kanas.jpg','喀纳斯湖'],
  [/^那拉提(?:镇|草原|景区)?$/,'CN','narat.jpg','那拉提草原']
] as const
const failed=ref(new Set<string>())
function photoError(event:Event){
  const target=event.currentTarget as HTMLImageElement
  failed.value.add(new URL(target.src).pathname.slice(1))
}
const scene=computed(()=>{
  const cities=multi.value?form.stops.map(s=>s.city):[props.city]
  for(const city of cities){
    const suffix=city.match(/[,，]\s*([A-Za-z]{2})$/)
    const name=city.slice(0,suffix?.index).trim().replace(/市$/,'')
    const country=(suffix?.[1] ||
      (city===form.destination ? preview.value?.country_code : ''))?.toUpperCase()
    if(name==='阿勒泰' && (!country || country==='CN')){
      const winter=['12','01','02'].includes(form.start?.slice(5,7))
      const file=winter?'altay-city-winter.jpg':'altay-city-summer.jpg'
      if(!failed.value.has(file)) return {file,label:winter?'阿勒泰 · 将军山':'阿勒泰 · 塘巴湖'}
    }
    const match=scenes.find(([pattern,code])=>pattern.test(name) &&
      (!country || code===country || (country==='CN' && code==='HK')))
    if(match && !failed.value.has(match[2])) return {file:match[2],label:match[3]}
  }
})
const days=computed(()=>Number.isInteger(form.days) && form.days>=1 && form.days<=15 ? form.days : 0)
const travelers=computed(()=>Number.isInteger(form.travelers) && form.travelers>=1 && form.travelers<=12 ? form.travelers : 0)
const dates=computed(()=>{
  if(!form.start) return '待选日期'
  const start=new Date(form.start+'T00:00:00Z')
  const end=new Date(start)
  end.setUTCDate(start.getUTCDate()+(days.value || 1)-1)
  const label=(d:Date)=>(d.getUTCMonth()+1)+'月'+d.getUTCDate()+'日'
  return days.value>1 ? label(start)+' — '+label(end) : label(start)
})
const money=(value:number)=>'¥'+value.toLocaleString('zh-CN')
const amount=computed(()=>form.budget && form.budget>0 && form.budget<=1000000 ? money(form.budget) : '预算待填')
const tip=computed(()=>{
  if(!multi.value && props.city!==form.destination) return '核对目的地后，规划建议会随之更新。'
  if(form.must && form.avoid) return '规划时会优先考虑必去地点，并避开你指定的地点。'
  if(form.must) return '规划时会优先安排必去地点，再搭配附近的景点。'
  if(form.avoid) return '规划时会尽量避开你指定的地点。'
  if(form.walk_limit!=null && String(form.walk_limit)!=='') return '每日步行上限 '+form.walk_limit+' 公里，规划时会考虑景点间的交通衔接。'
  return intro.value
})
</script>

<template>
  <aside class="condition-card condition-recap" aria-label="已选条件概览">
    <div class="condition-postcard">
      <img v-if="scene" :key="scene.file" :src="'/'+scene.file" :alt="scene.label" @error="photoError">
      <a v-if="scene" :href="scene.file.endsWith('.webp')?'/credits.html#home':'/credits.html#cover'"
        title="查看照片来源" target="_blank" rel="noopener"><MapPin/>{{scene.label}}<ExternalLink/></a>
      <strong :class="{compact:destination.length>7}">{{ destination || '你的目的地' }}</strong>
    </div>
    <div class="recap-body">
      <h2>已选条件概览</h2>
      <dl>
        <div>
          <dt><CalendarDays/>{{dates}}</dt>
          <dd>{{days ? days+'天'+(days>1?(days-1)+'晚':'') : '天数待填'}}</dd>
        </div>
        <div>
          <dt><Users/>{{travelers ? travelers+'人出行' : '人数待填'}}</dt>
          <dd>节奏 · {{form.pace}}</dd>
        </div>
        <div>
          <dt><Heart/>{{form.themes.join(' · ') || '不限兴趣'}}</dt>
          <dd v-if="form.landscape">{{form.landscape}}</dd>
        </div>
        <div v-if="days>1">
          <dt><BedDouble/>{{form.stay==='已安排'?'住宿已安排':form.stay==='智能推荐'?'智能推荐住宿':form.stay}}</dt>
          <dd v-if="form.stay!=='已安排'">{{form.rooms || '—'}} 间</dd>
        </div>
        <div>
          <dt>
            <Wallet/>全团预算
            <PopoverRoot>
              <PopoverTrigger class="budget-help" type="button" aria-label="查看预算说明"><CircleHelp/></PopoverTrigger>
              <PopoverPortal>
                <PopoverContent class="condition-cost-info" aria-label="预算说明" side="top" :side-offset="6" :collision-padding="12">
                  <header>预算说明<PopoverClose type="button" aria-label="关闭预算说明"><X/></PopoverClose></header>
                  <p>全团共用这笔预算，用于餐饮、门票、当地交通{{multi?'、城际交通':''}}{{days>1 && form.stay!=='已安排'?'和住宿':''}}等开销。</p>
                  <p v-if="form.fare && form.fare>0">其中为往返交通预留 {{money(form.fare)}}。</p>
                  <p v-else>往返交通费另计。可在「更多偏好」中预留这笔费用。</p>
                  <p v-if="days>1 && form.stay==='已安排'">已安排的住宿费另计。</p>
                </PopoverContent>
              </PopoverPortal>
            </PopoverRoot>
          </dt>
          <dd>{{amount}}</dd>
        </div>
      </dl>
      <p class="recap-tip"><Sparkles/>{{tip}}</p>
    </div>
  </aside>
</template>

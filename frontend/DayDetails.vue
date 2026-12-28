<script setup lang="ts">
import {Camera, ChevronRight, ExternalLink, MoonStar, Sunset} from 'lucide-vue-next'
import {useJourney} from './useJourney'
import MealStop from './MealStop.vue'

defineProps<{activeKey:string}>()
const {plan, dayIndex, draft, activeDay, sky, hotel, localIndex, outing, baseName, evening, stay, clock, show}=useJourney()
</script>
<template>
  <div v-if="activeDay && plan" class="day-content">
    <div v-if="sky && (sky.sunset!=null || sky.rain!=null)" class="light-times">
      <Sunset/><span v-if="sky.sunset!=null">日出 {{clock(sky.sunrise)}} · 日落 {{clock(sky.sunset)}}</span>
      <a v-if="sky.rain!=null" href="https://open-meteo.com/" target="_blank" rel="noopener">最高降水概率 {{sky.rain}}% · Open-Meteo</a>
    </div>
    <div data-map-key="hotel" v-if="hotel?.links[localIndex-1]" class="night-link">从{{hotel.name}}出发 · 距{{hotel.links[localIndex-1].next}}直线约 {{hotel.links[localIndex-1].out}} 公里</div>
    <div v-if="outing && activeDay.items[0]" class="outbound">
      <strong>{{clock(activeDay.items[0].start-outing.out)}} 从{{baseName}}出发</strong>
      <small>去程约 {{outing.out}} 分钟 · 返程约 {{outing.back}} 分钟</small>
      <small>{{outing.transport ? outing.transport+' · '+outing.transport_note : outing.routed?'OSRM 驾车路线，不含实时路况。':'未取得可用道路路线，按直线距离预估，实际车程可能更长。'}}</small>
    </div>
    <section class="visit-list">
      <div v-for="item in activeDay.items" :key="item.key" :data-map-key="item.food?'lunch':item.key"
        :class="{'visit-selected':activeKey===(item.food?'lunch':item.key),changed:draft && plan.day===activeDay.day && plan.changes.some(c=>c.key===item.key)}">
        <button class="leg" v-if="item.leg" @click="show('交通安排',item)">{{item.leg.mode}} · {{item.leg.estimated?'约':'预留'}} {{item.leg.minutes}} 分钟<template v-if="item.leg.distance && item.leg.mode==='步行'"> · {{item.leg.distance}} 公里</template><ChevronRight/></button>
        <MealStop v-if="item.food" :food="item.food" title="午餐" :start="item.start" :end="item.end"/>
        <template v-else>
          <button class="visit-title" @click="show('活动详情',item)">{{item.flexible?'弹性时间':item.place.name}} <ChevronRight/></button>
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
    <div v-if="outing && activeDay.items[0]" class="outbound">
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
</template>

<script setup lang="ts">
import {computed,onMounted,onBeforeUnmount,ref} from 'vue'
import TripMark from './TripMark.vue'
import {motion,useReducedMotion} from 'motion-v'
import {Check,Compass,MapPin,Plane,Route,CalendarDays,Search,Users} from 'lucide-vue-next'

const props=defineProps<{destination:string;days:number;people:number;phase:number;progress:string;elapsed:number;error:string;canCancel:boolean;revising:boolean}>()
defineEmits<{cancel:[]}>()
const reduced=useReducedMotion()
const modal=ref<HTMLDialogElement>()
onMounted(()=>modal.value?.showModal())
onBeforeUnmount(()=>modal.value?.close())
const labels=['理解需求','筛选地点','估算交通','安排行程']
const icons=[Search,MapPin,Route,CalendarDays]
const current=computed(()=>Math.max(0,props.phase))
const pictures:Record<string,string[]>={
  成都:['chengdu-photo.jpg','cases/case-panda.webp','cases/case-jinli.webp'],
  东京:['tokyo-photo.jpg','cases/case-senso.webp','cases/case-meiji.webp'],
  北京:['palace-snow.webp'],上海:['lujiazui-night.webp'],深圳:['futian-dusk.webp'],
  香港:['hong-kong.jpg'],巴黎:['paris-photo.jpg'],太原:['taiyuan-night.jpg'],大同:['datong-wall.jpg']
}
const scenes=computed(()=>props.destination.split(' → ').flatMap(name=>pictures[name.split(/[,，]/)[0].replace(/市$/,'')]?.slice(0,props.destination.includes(' → ')?1:3) || []).slice(0,3))
const pins=[[14,77],[40,57],[61,36],[85,26]]
const trail='M126 462 C280 475 196 365 360 342 S396 193 549 216 S655 180 765 156'
</script>
<template>
  <dialog ref="modal" class="journey-wait" aria-labelledby="wait-heading" @cancel.prevent>
    <header><TripMark/><span>行程规划</span></header>
    <div class="wait-content">
      <section class="wait-info">
        <div class="wait-kicker"><Route/>{{revising?'调整方案':'定制行程'}}</div>
        <h1 id="wait-heading">{{revising?'正在调整':'正在规划'}}<br>{{destination||'你的旅程'}}</h1>
        <div class="wait-meta"><CalendarDays/>{{days}} 天 <Users/>{{people}} 人同行</div>
        <ol class="phases" aria-label="规划阶段">
          <li v-for="(label,n) in labels" :key="label" :class="{reached:n<=current}" :aria-current="n===current?'step':undefined">
            <i><Check v-if="n<current"/><component v-else :is="icons[n]"/></i>{{label}}
          </li>
        </ol>
        <div role="status" class="wait-message">{{progress || '正在准备路线'}}</div>
        <p v-if="error" role="alert">{{error}}</p>
        <div class="wait-controls"><button v-if="canCancel" class="secondary" @click="$emit('cancel')">取消{{revising?'调整':'生成'}}</button>
          <small v-if="elapsed>=10">已等待 {{elapsed}} 秒 · 取消后保留条件</small>
        </div>
      </section>
      <div class="atlas" aria-hidden="true">
        <svg viewBox="0 0 900 600" preserveAspectRatio="none" class="terrain">
          <defs>
            <pattern id="graticule" width="76" height="76" patternUnits="userSpaceOnUse"><path d="M76 0H0V76" fill="none" stroke="#b7986726"/></pattern>
            <linearGradient id="lake" x2=".6" y2="1"><stop stop-color="#b7dde4"/><stop offset="1" stop-color="#6898ad"/></linearGradient>
            <path id="hill" d="M-100 -10Q-130 -70 -78 -94T5 -70C70 -52 94 -74 100 -24S43 42 53 72S-4 115 -22 75S-87 45 -100 -10Z"/>
          </defs>
          <rect width="900" height="600" fill="url(#graticule)"/>
          <path fill="#c9d6ae66" d="M0 0H485Q388 20 376 90T260 164Q170 173 160 230T0 330Z"/>
          <path fill="#ddc89944" d="M900 305C780 365 775 307 701 393S564 493 535 600H900Z"/>
          <g fill="none" stroke="#aa875e" stroke-width=".68" opacity=".23">
            <g v-for="(pos,j) in ['130 145','835 536','545 46','130 610']" :key="pos" :transform="'translate('+pos+') rotate('+(j*77-24)+')'">
              <use v-for="n in 23" :key="n" href="#hill" :transform="'scale('+(n*.123)+' '+(n*.079)+')'" vector-effect="non-scaling-stroke"/>
            </g>
          </g>
          <path d="M380 610Q527 580 527 512T627 403T694 303T765 253T910 66" fill="none" stroke="#afcbd2" stroke-width="6"/>
          <path fill="url(#lake)" stroke="#fff9eb" stroke-width="5" d="M462 585C414 542 512 540 526 484S555 440 594 402S634 301 673 296S718 334 687 368S686 434 644 458S610 531 553 541S482 600 462 585Z"/>
          <path d="M-40 270Q270 90 525 200T990 193M190 650C100 390 470 400 408 269S521 150 603 -30" stroke="#fffdf4" stroke-width="6" fill="none"/>
          <path :d="trail" stroke="#95857088" stroke-width="3" stroke-dasharray="7 7" fill="none"/>
          <path class="trail" :d="trail" stroke="#e46220" stroke-linecap="round" stroke-width="6" pathLength="100" :stroke-dasharray="[6,35,67,100][current]+' 100'" fill="none"/>
        </svg>
        <div class="compass-rose">N<Compass/></div>
        <motion.div v-for="([x,y],n) in pins" :key="n" class="waypoint" :class="{active:n===current,done:n<current}" :style="{left:x+'%',top:y+'%'}"
          :initial="reduced?false:{opacity:0,y:14}" :animate="{opacity:1,y:0}" :transition="{delay:n*.12}">
          <div><img v-if="scenes[n]" :src="'/'+scenes[n]" alt=""><component v-else :is="icons[n]"/></div>
          <span>{{labels[n]}}</span>
        </motion.div>
        <Plane class="flight" :style="{left:pins[current][0]+'%',top:pins[current][1]+'%'}"/>
        <small>规划进度示意</small>
      </div>
    </div>
  </dialog>
</template>
<style scoped>
.journey-wait {inset:0;margin:0;max-width:none;max-height:none;width:100%;height:100dvh;background:#fffaf1;color:#102e50;border-radius:0;box-shadow:none;animation:none}
:global(body:has(.journey-wait[open])) {overflow:hidden}
.journey-wait header,.wait-meta,.wait-kicker,.phases li,.wait-controls {display:flex;align-items:center;gap:12px}
.journey-wait header {height:var(--nav);padding-inline:3vw;background:#fffdf7;border-bottom:1px solid var(--line);justify-content:space-between}
.wait-content {display:grid;grid-template-columns:clamp(340px,32%,560px) 1fr;min-height:calc(100dvh - var(--nav))}
.wait-info {align-self:center;padding:clamp(24px,3.2vw,64px)}
.wait-info h1 {margin:.42em 0;font-size:clamp(32px,3.2vw,66px);letter-spacing:.04em;text-wrap:balance}
.wait-kicker {color:#ab4215;font-weight:650;font-size:.9rem}
.wait-meta {color:var(--muted);gap:8px}
.wait-meta svg+svg {margin-left:15px}
.phases {list-style:none;padding:0;margin:clamp(20px,4vh,44px) 0}
.phases li {font-size:clamp(16px,1.25vw,22px);color:#726b62;position:relative}
.phases li+li {margin-top:22px}
.phases li+li:before {content:"";position:absolute;left:18px;bottom:100%;height:22px;border-left:2px dashed var(--line)}
.phases i {display:grid;place-items:center;border-radius:50%;border:1px solid var(--line);width:38px;height:38px}
.phases .reached {color:var(--ink);font-weight:600}
.phases .reached i {background:#10345b;color:white;border:0}
.phases .reached:before {border-color:#163858;border-style:solid}
.phases [aria-current] i {background:#de5917;box-shadow:0 0 0 6px #f6a56f33}
.wait-message {padding:14px 0;border-top:1px solid var(--line);line-height:1.6;font-size:.95rem}
.wait-controls {flex-wrap:wrap}
.atlas {position:relative;overflow:hidden;background:radial-gradient(ellipse at 49% 55%,#fffcf5,#eee2ca)}
.terrain {position:absolute;width:100%;height:100%;inset:0}
.waypoint {position:absolute;text-align:center;translate:-50% -91%;color:#153354}
.waypoint div {display:grid;place-items:center;border-radius:50%;padding:4px;background:#fffaf1;box-shadow:0 5px 25px #283e3040;width:clamp(64px,min(9vw,13vh),148px);aspect-ratio:1;margin:auto}
.waypoint img {width:100%;height:100%;aspect-ratio:1;object-fit:cover;border-radius:50%}
.waypoint svg {width:45%;height:45%}
.waypoint span {display:block;margin:-6px auto 0;font-weight:550;position:relative;border-radius:8px;background:#fffaf0;box-shadow:0 3px 10px #65432020;padding:5px 11px;font-size:clamp(12px,1.16vw,20px)}
.active div {box-shadow:0 0 0 9px #ff9b4f33,0 0 0 20px #f887431c,0 14px 40px #e4753280}
.done span {color:white;background:#153354}
.active span {color:white;background:#cf4b13}
.flight {position:absolute;translate:-50% 70%;width:33px;height:33px;color:#df5217;fill:#fff7e8}
.trail,.flight {transition:all .8s ease}
@media(prefers-reduced-motion:no-preference){
  .active div {animation:breathe 2.5s ease-in-out infinite alternate}
  @keyframes breathe {to{box-shadow:0 0 0 12px #ff9b4f22,0 0 0 32px #f8874305,0 15px 54px #f38b3680}}
}
.compass-rose {position:absolute;left:8%;top:9%;color:#8e5d32;text-align:center;font:700 17px Georgia}
.compass-rose svg {display:block;width:70px;height:70px;stroke-width:.8}
.atlas small {position:absolute;bottom:16px;right:22px}
@media(max-width:800px){
  .wait-content {display:flex;flex-direction:column}
  .atlas {order:-1;height:clamp(245px,36svh,370px);flex:none}
  .wait-info {width:100%;padding:20px 6vw}
  .wait-info h1 {font-size:1.65rem}
  .wait-info br,.wait-kicker,.compass-rose {display:none}
  .phases {display:grid;grid-template-columns:1fr 1fr;gap:14px 10px}
  .phases li+li {margin-top:0}
  .phases li:before {display:none}
  .phases li {font-size:14px}
  .waypoint div {width:clamp(46px,11vw,72px)}
  .waypoint span {padding:3px 5px}
  .waypoint {translate:-50% -62%}
  .flight {width:22px;height:22px;translate:-50% 155%}
  .atlas small {font-size:.7rem;bottom:7px;right:8px}
}
@media(max-height:755px) and (min-width:801px){.waypoint div{width:clamp(58px,11vh,90px)}}
</style>

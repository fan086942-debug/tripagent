<script setup lang="ts">
import {ChevronDown} from 'lucide-vue-next'
import {ArrowRight} from 'lucide-vue-next'
import {useJourney} from './useJourney'
const {multi,back,modes, lodgings, form, minDate,refreshDate, hasWishes, transport, retry, generate, error}=useJourney()

</script>
<template>
<form @submit.prevent="generate" @input="retry=null;error=''">
        <h1 tabindex="-1">确认出行信息</h1>
        <p class="recap">{{form.themes.join('、') || '自由探索'}} · {{form.pace}}</p>
        <div v-if="multi" class="notice">
          <div v-for="(s,i) in form.stops" :key="s.city">{{i+1}} · {{s.city}}　{{s.days}} 天 <small v-if="i" style="display:inline">城际 · {{s.transport}}</small></div>
          <button type="button" @click="back">调整顺序与天数</button>
        </div>
        <small v-if="form.origin || form.return_to">{{form.origin?'出发地 · '+form.origin:''}}　{{form.return_to?'返程地 · '+form.return_to:''}}</small>
        <div class="fields essentials">
          <label>出发日期<input type="date" required :min="minDate" @focus="refreshDate" v-model="form.start"></label>
          <label>全团预算（元）<input id="budget" type="number" required min="1" max="1000000" placeholder="输入总金额" v-model.number="form.budget"></label>
          <label v-if="multi">旅行天数<input type="text" readonly :value="form.days+' 天'"></label>
          <label v-else>旅行天数（1～15）<input type="number" required min="1" max="15" v-model.number="form.days"></label>
          <label>同行人数<input type="number" required min="1" max="12" v-model.number="form.travelers" @change="form.rooms=Math.ceil(form.travelers/2)"></label>
        </div>
        <details ref="transport">
          <summary>往返交通与当地出行<small>{{form.arrival===form.departure ? form.arrival : form.arrival+' / '+form.departure}}{{form.fare ? ' · ¥'+form.fare : ''}}</small><ChevronDown/></summary>
          <div class="fields">
            <label>去程<select id="arrival" v-model="form.arrival"><option v-for="m in modes" :key="m">{{m}}</option></select></label>
            <label>返程<select id="departure" v-model="form.departure"><option v-for="m in modes" :key="m">{{m}}</option></select></label>
          </div>
          <div class="fields">
            <label>当地出行<select id="mobility" v-model="form.mobility"><option>智能推荐</option><option value="公共交通">地铁 / 公交</option><option>打车</option><option>自驾</option></select></label>
            <label>预留往返交通（元）<input type="number" min="0" max="1000000" placeholder="留空则另计" v-model.number="form.fare"></label>
          </div>
          <small>{{form.mobility==='自驾'||(form.mobility==='智能推荐' && [form.arrival,form.departure].includes('自驾'))?'自驾会预留停车时间，长途增加休息时间。':'公共交通线路和班次需另行核实。'}}</small>
        </details>
        <details v-if="form.days>1">
          <summary>住宿偏好<small>{{form.days-1}} 晚 · {{form.stay}}{{form.stay!=='已安排' && form.nightly ? ' · ¥'+form.nightly+'/晚' : ''}}</small><ChevronDown/></summary>
          <div class="fields">
            <label>住宿类型<select id="stay" v-model="form.stay"><option v-for="s in lodgings" :key="s">{{s}}</option></select></label>
            <label v-if="form.stay!=='已安排'">房间数<input type="number" required min="1" :max="form.travelers" v-model.number="form.rooms"></label>
          </div>
          <label v-if="form.stay!=='已安排'">每间每晚上限（元）<input type="number" min="1" max="1000000" placeholder="留空按总预算分配" v-model.number="form.nightly"></label>
        </details>
        <p v-if="hasWishes" class="hint">{{[form.must && '必去 '+form.must,form.avoid && '避开 '+form.avoid,form.walk_limit!=null && String(form.walk_limit)!=='' && '每日步行上限 '+form.walk_limit+' km'].filter(Boolean).join(' · ')}}</p>
        <div class="actions">
          <small><template v-if="multi">城际交通从全团预算中预留。<br></template>{{form.fare ? '已预留往返交通费' : '往返交通费另计'}}{{form.days>1 && form.stay==='已安排'?'，住宿费另计':''}}。<br>规划时向地图和天气服务发送目的地信息。</small>
          <button class="primary">生成行程<ArrowRight/></button>
        </div>
      </form>
</template>

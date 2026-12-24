<script setup lang="ts">
import {Shuffle} from 'lucide-vue-next'
import {Compass, ArrowRight} from 'lucide-vue-next'
import {useJourney} from './useJourney'
const {examples, example, composer, parse, prompt}=useJourney()

</script>
<template>
<form @submit.prevent="parse()">
        <h1 tabindex="-1">这次，想怎么旅行？</h1>
        <p>从一座城、一个村庄，或一件想做的事开始。</p>
        <div class="composer">
          <textarea ref="composer" aria-label="旅行想法" v-model="prompt" rows="2" maxlength="500" placeholder="说说你的旅行想法…" @keydown.ctrl.enter.prevent="parse()"></textarea>
          <div class="try-line" v-if="!prompt"><button type="button" @click="prompt=examples[example];composer?.focus()">{{examples[example]}}</button>
            <button type="button" aria-label="换个例子" @click="example=(example+1)%examples.length"><Shuffle/></button>
          </div>

          <small v-if="!prompt.trim()" class="input-hint">写下目的地或想做的事，就能查看建议。</small>
          <div class="actions"><button type="button" class="textlink" @click="parse(true)"><Compass/>还没想好去哪</button>
          <button class="primary" :disabled="!prompt.trim()">看看建议<ArrowRight/></button></div>
        </div>
      </form>
</template>

<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Compass, ArrowRight } from 'lucide-vue-next'
import App from './App.vue'
import { api } from './useApi'

type Session = { required: boolean; user: string | null }
const router = useRouter()
const session = ref<Session>()
const username = ref('')
const password = ref('')
const error = ref('')
const busy = ref(false)
const channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('tripagent-session')
let serial = 0

function expire() {
  serial++
  session.value = {required:true,user:null}
  password.value = ''
  error.value = '登录已过期，请重新登录。'
  busy.value = false
  void router.replace('/')
}

async function sync(action: 'check'|'login'|'logout'|'changed') {
  const id = ++serial
  error.value = ''
  busy.value = true
  if (action === 'changed') session.value = undefined
  try {
    const next = action === 'login'
      ? await api<Session>('session',{username:username.value.trim(),password:password.value},'POST')
      : await api<Session>('session',undefined,action === 'logout' ? 'DELETE' : 'GET')
    if (id !== serial) return
    if (action !== 'check') await router.replace('/')
    if (id !== serial) return
    session.value = next
    username.value = ''
    if (action === 'login' || action === 'logout') channel?.postMessage('changed')
  } catch (e) {
    if (id !== serial) return
    error.value = e instanceof Error ? e.message : '暂时无法连接服务，请重试。'
  } finally {
    if (id === serial) {
      password.value = ''
      busy.value = false
    }
  }
}

onMounted(() => {
  window.addEventListener('session-expired', expire)
  if (channel) channel.onmessage = () => void sync('changed')
  void sync('check')
})
onUnmounted(() => {
  window.removeEventListener('session-expired', expire)
  channel?.close()
})
</script>

<template>
  <template v-if="session && (!session.required || session.user)">
    <p v-if="error" class="logout-alert" role="alert">{{ error }} <button @click="sync('logout')">重新退出</button></p>
    <App :key="session.user ?? ''" :username="session.user ?? ''" @logout="!busy && sync('logout')" />
  </template>
  <main v-else class="auth" :class="{ scenic: session?.required }">
    <form v-if="session?.required" @submit.prevent="sync('login')">
      <strong><Compass aria-hidden="true"/> TripAgent</strong>
      <h1>登录我的旅行</h1>
      <label>账号<input v-model="username" autocomplete="username" maxlength="64" required /></label>
      <label>密码<input v-model="password" type="password" autocomplete="current-password" maxlength="256" required /></label>
      <p v-if="error" role="alert">{{ error }}</p>
      <button :disabled="busy || !username.trim() || !password">{{ busy ? '正在登录…' : '登录' }} <ArrowRight aria-hidden="true"/></button>
    </form>
    <div v-else-if="error" role="alert">{{ error }} <button @click="sync('check')">重试</button></div>
    <strong v-else role="status"><Compass aria-hidden="true"/> TripAgent</strong>
  </main>
</template>

<style scoped>
.auth { min-height:100svh; display:grid; place-items:center; padding:1.25rem }
.scenic { background:linear-gradient(#f8f6f046,#24494355),url('/palace-snow.webp') center/cover }
form { width:min(100%,24rem); padding:clamp(1.5rem,5vw,2.5rem); background:var(--paper); border-radius:1.25rem; box-shadow:0 1rem 4rem #142b2933 }
strong, h1 { font:700 1.55rem/1.3 var(--serif); color:var(--teal) }
strong { display:flex; align-items:center; gap:.5rem }
strong svg { color:var(--accent) }
h1 { margin:1.75rem 0 1.25rem }
label { display:block; margin-bottom:1rem }
input { display:block; width:100%; margin-top:.35rem; padding:.6rem .8rem; border:1px solid var(--line); background:var(--panel); border-radius:.6rem }
form button { width:100%; margin-top:.5rem; padding:.75rem; color:white; background:#c6501a; border-radius:.6rem }
form button:disabled { opacity:.45; cursor:not-allowed }
[role=alert] { color:var(--accent) }
.logout-alert { text-align:center }
</style>

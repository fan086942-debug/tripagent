import { computed, ref } from 'vue'
import { defaultProvider } from './maps'
import type { Provider, Point } from './mapTypes'

const mode = ref<'auto' | Provider>('auto')

export function useMapProvider(city: () => Point | undefined | null) {
  const automatic = computed(() => defaultProvider(city() || {}))
  const provider = computed(() => mode.value === 'auto' ? automatic.value : mode.value)
  const providerLabel = computed(() => provider.value === 'amap' ? '高德地图' : 'Google 地图')
  return { mode, provider, providerLabel }
}
import './style.css'
import {createApp} from 'vue'
import {createRouter,createWebHashHistory} from 'vue-router'
import AuthShell from './AuthShell.vue'
import StartStep from './StartStep.vue'
import DiscoverStep from './DiscoverStep.vue'

const router=createRouter({
  history:createWebHashHistory(),
  scrollBehavior:(to,from,saved)=>saved || (to.name==='result' && to.path===from.path ? false : {top:0}),
  routes:[
    {path:'/',name:'start',component:StartStep},
    {path:'/discover',name:'discover',component:DiscoverStep},
    {path:'/style',redirect:'/confirm'},
    {path:'/confirm',name:'confirm',component:()=>import('./ConfirmStep.vue')},
    {path:'/trip/:id',name:'result',component:()=>import('./ResultStep.vue')},
    {path:'/:pathMatch(.*)*',redirect:'/'}
  ]
})
const app=createApp(AuthShell).use(router)
router.isReady().then(()=>app.mount('#app'))

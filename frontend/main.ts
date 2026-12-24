import {createApp} from 'vue'
import {createRouter,createWebHashHistory} from 'vue-router'
import AuthShell from './AuthShell.vue'
import StartStep from './StartStep.vue'
import DiscoverStep from './DiscoverStep.vue'
import StyleStep from './StyleStep.vue'
import ConfirmStep from './ConfirmStep.vue'
import './style.css'
import './trip.css'
import './planning.css'
import './flow.css'

const router=createRouter({
  history:createWebHashHistory(),
  scrollBehavior:(_,__,saved)=>saved||{top:0},
  routes:[
    {path:'/',name:'start',component:StartStep},
    {path:'/discover',name:'discover',component:DiscoverStep},
    {path:'/style',name:'style',component:StyleStep},
    {path:'/confirm',name:'confirm',component:ConfirmStep},
    {path:'/trip/:id',name:'result',component:()=>import('./ResultStep.vue')},
    {path:'/:pathMatch(.*)*',redirect:'/'}
  ]
})
const app=createApp(AuthShell).use(router)
router.isReady().then(()=>app.mount('#app'))

import { createRouter, createWebHistory } from 'vue-router'

const routes = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
  },
  {
    path: '/',
    name: 'home',
    component: () => import('@/views/HomeView.vue'),
  },
  {
    path: '/fog',
    name: 'fog-pipeline',
    component: () => import('@/views/FogPipelineView.vue'),
  },
]

export const router = createRouter({
  history: createWebHistory(),
  routes,
})

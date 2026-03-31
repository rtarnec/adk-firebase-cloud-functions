<script setup>
import { useRouter } from 'vue-router'
import { useCurrentUser, useFirebaseAuth } from 'vuefire'
import { signOut } from 'firebase/auth'

const auth = useFirebaseAuth()
const router = useRouter()
const currentUser = useCurrentUser()

async function logout() {
  await signOut(auth)
  router.push('/login')
}
</script>

<template>
  <nav class="app-nav">
    <RouterLink to="/">Home</RouterLink>
    <RouterLink to="/fog">Fog Pipeline</RouterLink>
    <span class="nav-spacer" />
    <span v-if="currentUser" class="nav-user">{{ currentUser.email }}</span>
    <button v-if="currentUser" @click="logout" class="btn-logout">Logout</button>
    <RouterLink v-else to="/login">Login</RouterLink>
  </nav>
  <main>
    <RouterView />
  </main>
</template>

<style>
.app-nav {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 12px 24px;
  background: #1a73e8;
}
.app-nav a {
  color: white;
  text-decoration: none;
  font-weight: 500;
}
.app-nav a.router-link-active {
  text-decoration: underline;
}
.nav-spacer { flex: 1; }
.nav-user { color: rgba(255,255,255,0.85); font-size: 0.875rem; }
.btn-logout {
  background: rgba(255,255,255,0.2);
  color: white;
  border: 1px solid rgba(255,255,255,0.4);
  border-radius: 4px;
  padding: 4px 12px;
  cursor: pointer;
  font-size: 0.875rem;
}
.btn-logout:hover { background: rgba(255,255,255,0.3); }
main {
  padding: 24px;
}
</style>


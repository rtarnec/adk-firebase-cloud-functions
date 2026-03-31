<script setup>
import { ref } from 'vue'
import { useRouter } from 'vue-router'
import { useFirebaseAuth } from 'vuefire'
import {
  signInWithEmailAndPassword,
  GoogleAuthProvider,
  signInWithPopup,
} from 'firebase/auth'

const auth = useFirebaseAuth()
const router = useRouter()

const email = ref('')
const password = ref('')
const error = ref(null)
const isLoading = ref(false)

async function loginWithEmail() {
  error.value = null
  isLoading.value = true
  try {
    await signInWithEmailAndPassword(auth, email.value, password.value)
    router.push('/')
  } catch (err) {
    error.value = friendlyError(err.code)
  } finally {
    isLoading.value = false
  }
}

async function loginWithGoogle() {
  error.value = null
  isLoading.value = true
  try {
    await signInWithPopup(auth, new GoogleAuthProvider())
    router.push('/')
  } catch (err) {
    error.value = friendlyError(err.code)
  } finally {
    isLoading.value = false
  }
}

function friendlyError(code) {
  const messages = {
    'auth/invalid-credential': 'Invalid email or password.',
    'auth/user-not-found': 'No account with this email.',
    'auth/wrong-password': 'Incorrect password.',
    'auth/too-many-requests': 'Too many attempts. Try again later.',
    'auth/popup-closed-by-user': 'Login cancelled.',
  }
  return messages[code] ?? 'Login error. Please try again.'
}
</script>

<template>
  <div class="login-page">
    <div class="login-card">
      <h1>Login</h1>

      <form @submit.prevent="loginWithEmail">
        <div class="field">
          <label for="email">Email</label>
          <input
            id="email"
            v-model="email"
            type="email"
            autocomplete="email"
            required
            :disabled="isLoading"
          />
        </div>

        <div class="field">
          <label for="password">Password</label>
          <input
            id="password"
            v-model="password"
            type="password"
            autocomplete="current-password"
            required
            :disabled="isLoading"
          />
        </div>

        <p v-if="error" class="error">{{ error }}</p>

        <button type="submit" :disabled="isLoading" class="btn-primary">
          {{ isLoading ? 'Logging in...' : 'Log in' }}
        </button>
      </form>

      <div class="divider"><span>or</span></div>

      <button @click="loginWithGoogle" :disabled="isLoading" class="btn-google">
        <img src="https://www.gstatic.com/firebasejs/ui/2.0.0/images/auth/google.svg" alt="Google" width="18" />
        Continue with Google
      </button>
    </div>
  </div>
</template>

<style scoped>
.login-page {
  display: flex;
  justify-content: center;
  align-items: center;
  min-height: calc(100vh - 48px);
}
.login-card {
  background: white;
  border-radius: 8px;
  box-shadow: 0 2px 12px rgba(0,0,0,0.1);
  padding: 40px;
  width: 100%;
  max-width: 400px;
}
h1 { margin: 0 0 24px; font-size: 1.5rem; color: #333; }
.field { display: flex; flex-direction: column; gap: 4px; margin-bottom: 16px; }
.field label { font-size: 0.875rem; color: #555; }
.field input {
  padding: 10px 12px;
  border: 1px solid #ddd;
  border-radius: 4px;
  font-size: 1rem;
}
.field input:focus { outline: none; border-color: #1a73e8; }
.btn-primary {
  width: 100%;
  padding: 10px;
  background: #1a73e8;
  color: white;
  border: none;
  border-radius: 4px;
  font-size: 1rem;
  cursor: pointer;
  margin-top: 8px;
}
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.divider {
  text-align: center;
  margin: 20px 0;
  position: relative;
  color: #999;
  font-size: 0.875rem;
}
.divider::before, .divider::after {
  content: '';
  position: absolute;
  top: 50%;
  width: 42%;
  height: 1px;
  background: #ddd;
}
.divider::before { left: 0; }
.divider::after { right: 0; }
.btn-google {
  width: 100%;
  padding: 10px;
  background: white;
  border: 1px solid #ddd;
  border-radius: 4px;
  font-size: 1rem;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
}
.btn-google:hover { background: #f5f5f5; }
.btn-google:disabled { opacity: 0.6; cursor: not-allowed; }
.error { color: #d32f2f; font-size: 0.875rem; margin-bottom: 8px; }
</style>

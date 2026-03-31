import { initializeApp } from 'firebase/app'

// Get these values from the Firebase console:
// Project settings → General → Your apps → SDK setup and configuration

const firebaseConfig = {
  apiKey: "xxxx",
  authDomain: "xxxx.firebaseapp.com",
  projectId: "xxxx",
  storageBucket: "xxxx.appspot.com",
  messagingSenderId: "xxxx",
  appId: "xxxx"
};

export const app = initializeApp(firebaseConfig)

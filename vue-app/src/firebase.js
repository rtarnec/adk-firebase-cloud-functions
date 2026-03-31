import { initializeApp } from 'firebase/app'

// Get these values from the Firebase console:
// Project settings → General → Your apps → SDK setup and configuration

const firebaseConfig = {
  apiKey: "AIzaSyBYxWYy4_pJEBpez7WjwiRu8JVdSMIR6tY",
  authDomain: "adk-firebase-cloud-functions.firebaseapp.com",
  projectId: "adk-firebase-cloud-functions",
  storageBucket: "adk-firebase-cloud-functions.firebasestorage.app",
  messagingSenderId: "271763155382",
  appId: "1:271763155382:web:1eae55691bedb3f31af917"
};

export const app = initializeApp(firebaseConfig)

/**
 * services/agentService.js
 * Service for calling ADK agents via Firebase Callable Cloud Functions.
 * Compatible with Vue.js 3 + Firebase v9 modular.
 *
 * Usage in a Vue 3 component:
 *   import { agentService } from '@/services/agentService'
 */

import { getFunctions, httpsCallable } from 'firebase/functions'
import { getFirestore, doc, onSnapshot } from 'firebase/firestore'
import { getApp } from 'firebase/app'

const REGION = 'europe-west1'

function functions() {
  return getFunctions(getApp(), REGION)
}

function firestore() {
  return getFirestore(getApp())
}

export const agentService = {

  /**
   * Creates an ADK session for the current user.
   * @param {string} agentName
   * @param {{ sessionId?: string, initialState?: object }} options
   * @returns {Promise<{ sessionId: string, agentName: string }>}
   */
  async createSession(agentName, options = {}) {
    const fn = httpsCallable(functions(), 'create_session')
    const result = await fn({
      agentName,
      sessionId: options.sessionId,
      initialState: options.initialState ?? {},
    })
    return result.data
  },

  /**
   * Invokes an agent and returns the final response (synchronous mode).
   * @param {string} agentName
   * @param {string} message
   * @param {string|undefined} sessionId
   * @returns {Promise<{ response: string, sessionId: string, agentName: string }>}
   */
  async runAgent(agentName, message, sessionId) {
    const fn = httpsCallable(functions(), 'run_agent', { timeout: 300_000 })
    const result = await fn({ agentName, message, sessionId })
    return result.data
  },

  /**
   * Invokes an agent in pseudo-streaming mode via Firestore.
   * Returns an unsubscribe function to stop listening.
   *
   * @param {string} agentName
   * @param {string} message
   * @param {string|undefined} sessionId
   * @param {{ onChunk: Function, onDone: Function, onError?: Function }} callbacks
   * @returns {Promise<Function>} unsubscribe
   *
 * Example in a Vue 3 component:
 *   const unsubscribe = await agentService.runAgentStream(...)
 *   // In onBeforeUnmount(): if (unsubscribe) unsubscribe()
   */
  async runAgentStream(agentName, message, sessionId, callbacks) {
    const fn = httpsCallable(functions(), 'run_agent_stream', { timeout: 300_000 })
    const result = await fn({ agentName, message, sessionId })
    const { streamDocPath } = result.data

    let lastChunkIndex = 0
    const streamRef = doc(firestore(), streamDocPath)

    const unsubscribe = onSnapshot(
      streamRef,
      (snapshot) => {
        if (!snapshot.exists()) return
        const data = snapshot.data()

        const newChunks = data.chunks.slice(lastChunkIndex)
        newChunks.forEach((chunk) => callbacks.onChunk(chunk.text))
        lastChunkIndex = data.chunks.length

        if (data.status === 'done') {
          unsubscribe()
          callbacks.onDone(data.finalResponse, data.sessionId ?? '')
        }
        if (data.status === 'error') {
          unsubscribe()
          callbacks.onError?.(data.error ?? 'Unknown error')
        }
      },
      (error) => {
        callbacks.onError?.(error.message)
      }
    )

    return unsubscribe
  },

  /**
   * Deletes an ADK session.
   * @param {string} sessionId
   */
  async deleteSession(sessionId) {
    const fn = httpsCallable(functions(), 'delete_session')
    await fn({ sessionId })
  },
}

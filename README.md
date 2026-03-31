# Agentic AI on Firebase: Building a Multi-Agent Pipeline with Google ADK and Cloud Functions

A multi-agent writing pipeline deployed on **Firebase Cloud Functions (2nd gen)** using the **Google Agent Development Kit (ADK)**. The pipeline iteratively improves text readability by measuring and optimizing the [Gunning Fog Index](https://en.wikipedia.org/wiki/Gunning_fog_index).

## 📄 Companion Article

For a detailed walkthrough of the architecture, design decisions, and step-by-step implementation, read the full Medium article:

👉 **[Agentic AI on Firebase: Building a Multi-Agent Pipeline with Google ADK and Cloud Functions](https://medium.com/firebase-tips-tricks/agentic-ai-on-firebase-building-a-multi-agent-pipeline-with-google-adk-and-cloud-functions-9e790bfc9ddf)**

The article covers: ADK core concepts (LlmAgent, BaseAgent, LoopAgent), the asyncio challenge on Cloud Functions, Firestore-based session persistence, dynamic prompt management, the Vue.js frontend integration, and an honest comparison of deployment options (Cloud Functions vs Cloud Run vs Vertex AI Agent Engine).

## How It Works

Three specialized agents collaborate in a loop:

1. **Writer** (LlmAgent) — Generates or rewrites text on a given topic
2. **Fog Checker** (BaseAgent) — Computes the Gunning Fog Index using `textstat`
3. **Fog Evaluator** (LlmAgent) — Decides whether the score is within target range (12–14) or requests another rewrite

The loop runs up to 5 iterations until the readability target is met.

## Architecture

```
Vue.js 3 (Firebase Hosting)
    │
    ▼
Firebase Cloud Functions (Python 3.11, 2nd gen)
    │
    ├── Google ADK (LoopAgent → SequentialAgent)
    │       ├── Writer (LlmAgent, Gemini 2.5 Flash)
    │       ├── FogChecker (BaseAgent + textstat)
    │       └── FogEvaluator (LlmAgent)
    │
    ├── Firestore (session storage + dynamic prompts)
    └── Firebase Auth (Google sign-in)
```

## Project Structure

```
├── functions/                  # Firebase Cloud Functions (Python)
│   ├── main.py                 # Entry point: create_session, run_agent
│   ├── requirements.txt
│   ├── agents/
│   │   ├── catalogue.py        # Agent registry with dynamic prompts
│   │   ├── fog_agents.py       # Pipeline agent definitions
│   │   └── fog_tools.py        # Fog Index computation tool
│   └── services/
│       ├── firestore_session_service.py  # ADK session persistence
│       └── prompt_service.py             # Dynamic prompt management
├── vue-app/                    # Frontend (Vue.js 3 + Vite)
│   └── src/
│       ├── views/
│       │   ├── FogPipelineView.vue   # Main pipeline UI
│       │   ├── LoginView.vue
│       │   └── HomeView.vue
│       ├── services/
│       │   └── agentService.js       # Cloud Function client calls
│       ├── firebase.js               # Firebase config
│       └── router/index.js
├── firebase.json               # Firebase project configuration
├── firestore.rules
└── firestore.indexes.json
```

## Prerequisites

- [Node.js](https://nodejs.org/) (v18+)
- Python 3.10 – 3.13 (this project uses 3.11; Firebase defaults to 3.13)
- [Firebase CLI](https://firebase.google.com/docs/cli) (`npm install -g firebase-tools`)
- A Firebase project with **Firestore**, **Authentication** (Google provider), and **Cloud Functions** enabled
- A Google Cloud project with the **Vertex AI API** enabled (for Gemini)

## Setup

### 1. Clone and configure Firebase

```bash
git clone https://github.com/<your-username>/adk-cloud-functions.git
cd adk-cloud-functions
firebase login
firebase use --add   # Select your Firebase project
```

### 2. Configure the frontend

```bash
cd vue-app
npm install
```

Edit `src/firebase.js` and replace the placeholder values with your Firebase project config (find them in the Firebase console: **Project settings → General → Your apps → SDK setup and configuration**).

### 3. Set up Python environment

```bash
cd ../functions
python3.11 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

### 4. Deploy

```bash
cd ..
firebase deploy
```

This deploys Cloud Functions, Firestore rules, and builds + deploys the Vue.js app to Firebase Hosting.

## Local Development

**Frontend:**
```bash
cd vue-app
npm run dev
```

**Note:** The frontend calls deployed Cloud Functions. For a fully local setup, you can use the [Firebase Emulator Suite](https://firebase.google.com/docs/emulator-suite).

## Key Technologies

| Component | Technology |
|-----------|-----------|
| AI Framework | [Google ADK](https://google.github.io/adk-docs/) |
| LLM | Gemini 2.5 Flash |
| Backend | Firebase Cloud Functions (2nd gen, Python 3.11) |
| Database | Cloud Firestore |
| Auth | Firebase Authentication (Google sign-in) |
| Frontend | Vue.js 3 + Vite |
| Hosting | Firebase Hosting |
| Readability | [textstat](https://pypi.org/project/textstat/) + [nltk](https://www.nltk.org/) |

## License

MIT

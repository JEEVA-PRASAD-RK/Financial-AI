# Fin AI — AI-Powered Financial Assistant

Fin AI is a financial assistant with a FastAPI backend and a static HTML/CSS/JavaScript frontend. It includes document-based financial question answering, financial-rate data, account authentication, and personal finance features.

## Features

- Financial question answering backed by financial documents and retrieval
- FastAPI backend
- MySQL database integration
- Static frontend pages for authentication, dashboard, investments, net worth, notifications, and profile
- PDF/document parsing utilities
- Financial-rate endpoints

## Technology

- Python and FastAPI
- MySQL
- FAISS and Sentence Transformers for document retrieval
- HTML, CSS, and JavaScript
- A lightweight, accessible HTML/CSS/JavaScript theme switch
- OpenRouter-compatible LLM API integration

## Frontend Build

The application remains a static HTML/CSS/JavaScript frontend. The theme switch is bundled separately with esbuild and mounted into the existing pages:

```text
npm install
npm run build:frontend
```

The build writes the browser-ready toggle assets to `frontend/theme-toggle-bundle/`.

## Authentication

Registration and password-reset codes expire after ten minutes and are consumed once. OTP creation/resend changes are committed only after email delivery succeeds. Authenticated frontend requests attach the JWT stored in `localStorage` as a bearer token; private API routes verify that token and constrain user-scoped data to its account.

## Repository Structure

```text
backend/
  main.py
  config.py
  rag.py
  rates.py
  requirements.txt
  documents/
documents/
frontend/
README.md
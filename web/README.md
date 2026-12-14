# RC Design Suite web app

React + TypeScript page for the beam designer. It talks to the FastAPI
server in `../api`, which wraps the Python design engine.

## Run it locally

From the repository root, in one terminal:

```
pip install -r requirements.txt
uvicorn api.main:app --reload
```

In a second terminal:

```
cd web
npm install
npm run dev
```

Open http://localhost:5173. Calls to `/api` are forwarded to port 8000.

## One-process build

```
cd web && npm run build
cd .. && uvicorn api.main:app
```

The API then serves the built page at http://localhost:8000 and the API
docs at http://localhost:8000/docs.

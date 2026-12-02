# A Pinch of Planning

A Pinch of Planning is a mobile app for planning meals, shopping for groceries, tracking what I have on hand, and seeing how much I spend. This repository (Mobile-Backend repository) contains the FastAPI backend. The React Native app lives in the (Mobile-Frontend repository)(https://github.com/nicoletimko-rgb/Mobile-Frontend).

## How to use it

1. **Cookbook:** Save a recipe with ingredients and directions, a link, or a photo. Add ingredient quantities to recipes you want Shop to use.
2. **Plan:** Tap **Add meal** on a day and choose Breakfast, Lunch, Dinner, or Snack. Pick a saved recipe or type a meal title. Meals entered by title appear on the calendar, and saved recipes with ingredients can also feed the grocery list.
3. **Shop:** Tap **Build from this week’s plan** to see what you still need, or add items by hand. Check off what you bought and tap **Back from store**. Add optional expiration dates on the list and optional prices or a trip total during checkout. Saving moves the checked items into Inventory.
4. **Budget:** Set a weekly goal and see how much you’ve used. Browse weekly and monthly spending charts and past trips by year. You can log a trip with just a date and total, edit a saved total, or attach a receipt photo later.

## Features I’m most proud of

- **The plan-to-shopping workflow.** Shop combines ingredients across planned meals and subtracts what’s already in Inventory. If a recipe needs 1 lb of ground beef and I have 8 oz, the list shows 0.5 lb. If I already have enough, I can still choose **Add anyway**.
- **The weekly budget progress bar.** This is the feature I implemented myself. I adapted the app’s existing chart styles so a full bar represents the weekly goal. The label shows the actual percentage used, and the bar changes color from blue to red when spending exceeds the goal. 

## Run on a phone using the hosted backend

Install Node.js 24 LTS and a version of Expo Go compatible with Expo SDK 58 on your iPhone or Android phone. Clone the frontend and install its dependencies:

```bash
git clone https://github.com/nicoletimko-rgb/Mobile-Frontend.git
cd Mobile-Frontend/mobile
npm ci
```

Create `Mobile-Frontend/mobile/.env` and add the public API URL:

```dotenv
EXPO_PUBLIC_API_URL=https://mobile-backend-8pq8.onrender.com/api/v1
```

Run `npm start`. Connect your phone and computer to the same Wi-Fi and scan the terminal QR code to open the app in Expo Go. On a physical iPhone, sign in to the same Expo account in Expo Go and the Expo CLI. If the network blocks the connection, try `npm start -- --tunnel`. Keep Expo running while using this setup. The Python server runs on Render for this option. [Expo device setup](https://docs.expo.dev/get-started/set-up-your-environment/?device=physical&mode=expo-go&platform=ios)

The [hosted health endpoint](https://mobile-backend-8pq8.onrender.com/api/v1/health) should return `{"status":"ok"}` when the API and database are ready.

## Run the backend locally

Use Python 3.12. From the parent directory where you want to clone the repo:

```bash
git clone https://github.com/nicoletimko-rgb/Mobile-Backend.git
cd Mobile-Backend/backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

The backend creates `backend/from-scratch.sqlite3` by default. Keep that file to preserve saved data between runs. Check the local server at [the health endpoint](http://127.0.0.1:8000/api/v1/health) or explore it in [FastAPI’s API docs](http://127.0.0.1:8000/docs).

To use the local backend from a physical phone, follow the Expo setup above and set `EXPO_PUBLIC_API_URL` to `http://YOUR-COMPUTER-LAN-IP:8000/api/v1` in the frontend’s `mobile/.env`. Replace `YOUR-COMPUTER-LAN-IP` with your computer’s Wi-Fi IP address. Keep both servers running and restart Expo after changing the URL.

## Tests

From the `backend` directory with the virtual environment active:

```bash
python -m pytest -q
```

The tests use temporary SQLite databases and cover quantity conversion, meal planning, grocery list generation, checkout, recipe attachments, and spending. [GitHub Actions](.github/workflows/tests.yml) runs the suite on pushes and pull requests.

## Configuration and secrets

- Local development and tests require no API keys. SQLite works with the default settings. [`backend/.env.example`](backend/.env.example) documents the optional `DATABASE_URL` override.
- Keep any private `DATABASE_URL` or credentials in the ignored `backend/.env` file locally or in Render’s Environment settings when deployed. Keep local SQLite files out of Git as well.
- `EXPO_PUBLIC_API_URL` is a public server address bundled with the mobile app. Use `EXPO_PUBLIC_` variables only for values that can be shared publicly.

## AI Use

I used Codex to help implement and debug substantial parts of my app, including the Cookbook's recipe links and photos, the weekly Plan calendar, the Shop workflow from meal planning through inventory checkout, and Budget's spending charts and receipt logging. I wrote the weekly budget progress bar myself, using the existing chart as a model and asking Codex to explain the JavaScript. The prompts for the AI-assisted work are documented in `prompt_log.txt.`
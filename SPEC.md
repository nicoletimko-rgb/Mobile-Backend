# From Scratch — Application Specification

## 1. Product overview

From Scratch is a personal mobile grocery management, recipe, meal planning, and spending application. It connects the entire weekly cooking workflow: save recipes, plan meals, determine what is already available, generate a consolidated grocery list, shop, scan receipts, update inventory, cook meals, and review spending and historical plans.

The app is designed initially for one user shopping primarily at Trader Joe's, but supports arbitrary stores. It must not depend on live Trader Joe's inventory or prices. Prices are learned from confirmed purchases and manual entries.

### Goals
- Reduce unnecessary grocery purchases by using existing inventory and overlapping ingredients.
- Make grocery shopping and inventory maintenance quick and practical.
- Provide a personal cookbook with manual, website, and photo imports.
- Preserve weekly meal plans and actual cooking history.
- Track grocery budgets, actual spending, and product price trends.
- Demonstrate meaningful full-stack development and independently implemented algorithms.

### Non-goals
No checkout, delivery integration, live retailer stock guarantees, social network, mandatory account creation, or nutrition/medical advice. Do not require ML training or a paid external recipe catalog for core functionality.

## 2. Technology and architecture

- Frontend: Expo, React Native, TypeScript, Expo Router.
- Backend: Python, FastAPI, Pydantic, SQLAlchemy, SQLite with migrations (Alembic).
- Networking: JSON REST endpoints; multipart uploads for images. Configure API base URL through `EXPO_PUBLIC_API_URL`; never put secrets in public Expo variables.
- Charts: React Native-compatible chart library, such as Gifted Charts, with accessible numeric summaries.
- Camera and photo selection: Expo Camera and Expo ImagePicker.
- Recipe website extraction: supported Schema.org Recipe JSON-LD, optionally `recipe-scrapers`.
- Photo extraction: configurable multimodal API supporting structured output; use a backend-only API key. Optional local OCR alternative.
- Optional product barcode lookup: Open Food Facts; manual fallback required.
- Optional recipe discovery: Spoonacular or TheMealDB, subject to access and quota checks.
- Local development: run backend on a computer accessible to the physical phone over the local network; configure LAN address, not phone localhost. For remote use, deploy behind HTTPS with persistent storage and authentication before exposing personal data.

The backend owns business rules, database writes, calculations and external API calls. The frontend owns navigation, forms, display, loading/error states and confirmation workflows. No mock data may silently substitute for real data in production.

## 3. Visual design and navigation

Use a warm, minimal kitchen-inspired design: cream backgrounds, sage green accents, warm neutral cards, readable dark text, rounded corners, and food photography where useful. Use red/amber sparingly for over-budget, low-stock, and error states. Support accessible contrast, screen-reader labels, dynamic text, and large touch targets. Never rely solely on color to communicate status.

Primary navigation: Home, Kitchen, Cookbook, Plan, Shop, Budget. On small phones use five tabs (Home, Kitchen, Cookbook, Plan, More) with Shop and Budget prominently accessible from Home and More; alternatively use a six-tab layout only if labels remain readable. Detail screens use stack navigation. Preserve unfinished form edits or prompt before discarding them.

## 4. Home dashboard

Show current week and greeting, actual spending versus weekly budget, remaining budget, today's planned meals and their status, upcoming shopping list count, low-stock and user-entered use-soon items, and shortcuts to scan receipt, add recipe, add ingredient, and plan meals. Show a useful empty state for new users. All summaries derive from stored data; tapping a summary opens the relevant screen. Refresh after mutations and on screen focus.

## 5. My Kitchen — inventory

### Inventory list
Group by fridge, freezer, pantry or custom location. Search by ingredient/product name; filter by category, location, low stock, use-soon and out of stock. Display quantity, unit, optional package size, purchase date, and optional expiration date. Support adding, editing, deleting/archiving, and restoring stock. Keep zero-stock items available for restocking but hide by default.

### Inventory updates
Allow quick +/- adjustments and precise quantity entry. Record use, purchase, correction, and discard events with timestamps. Prevent negative stock; show a warning and allow a corrected amount rather than silently clamping. Support multiple lots of the same ingredient, consuming earliest-expiring known lots first, then oldest purchased lots. Display total available quantity in a compatible canonical unit. User can override lot selection.

Add groceries manually, from confirmed shopping trips, or optionally via barcode lookup. Unknown package size must be confirmed before converting packages into recipe units. Expiration dates are user-entered or clearly labeled estimates, never guarantees of food safety.

## 6. My Cookbook

### Recipe collection
Search, sort, filter by meal type, tags, favorites, cooking time, ingredient availability, and rating. Recipe cards display title, optional image, time, servings, and availability summary. Support create, edit, duplicate, archive, favorite, rate, and add personal notes/photos.

### Recipe editor
Fields: title (required), description, source URL, image, prep/cook time, servings (>0), category/tags, ordered ingredient rows, ordered instruction steps, notes and rating. Each ingredient row has raw text, canonical ingredient mapping, quantity, unit, optional flag and preparation note. Support quantities such as 1/2, 1 1/2, decimals and ranges; unresolved amounts or 'to taste' remain explicitly unresolved. Save drafts and validate before using recipes in automatic planning.

### Website import
User pastes an HTTP(S) recipe URL. Backend retrieves allowed public pages, extracts Recipe JSON-LD or supported scraper fields, maps them to a draft, and presents an editable preview. Preserve source attribution/link. Do not bypass paywalls or access controls; respect site terms and avoid redistributing protected content. Reject private/internal addresses, unsafe redirects and unsupported schemes; enforce timeouts and response size limits. On unsupported pages, offer manual entry or pasted text.

### Photo import
User photographs a recipe card, cookbook page or screenshot, or selects an image. Backend extracts title, ingredients, amounts, units, instructions and servings into structured JSON. Unknown fields must be null or flagged, never invented. Show image and editable draft; require confirmation before saving. A photo of a finished meal alone cannot reliably recover an exact recipe; offer manual entry instead. Allow optional cover photo independent of extraction.

### Recipe detail and cooking
Show scaled ingredients and instructions, availability by ingredient, missing quantities, source, notes and rating. Serving adjustment scales numeric quantities by requested/original servings without modifying the saved base recipe. Add missing items to shopping list or add recipe to meal plan. Mark cooked with a confirmation of actual servings and amounts used; atomically record cooking event and deduct inventory. Warn about insufficient or unresolved quantities. Prevent duplicate deduction when tapped twice; allow undo through compensating inventory events.

## 7. Weekly meal planner

Calendar defaults to Monday–Sunday in the user's local timezone. Navigate past/future weeks. Support breakfast, lunch, dinner, snacks, multiple meals per slot, leftovers, and free-text meals. Add saved recipes with serving counts, move/copy/remove entries, and mark planned/cooked/skipped. Historical plans remain available; duplicate a previous week without copying cooked status or inventory deductions. Preserve a recipe snapshot for historical meals so later edits do not rewrite history.

Display planned ingredient demand, current stock coverage, overlapping ingredients, estimated grocery cost and unknown-price count. Generate or refresh grocery list for selected date range and uncooked meals. Do not reserve or deduct stock merely because a meal is planned. Already cooked meals must not be counted again in future demand. Allow manual plans regardless of recommendation availability.

### Smart suggestions
Suggest saved recipes using current stock, available quantities, ingredient overlap with other planned meals, user ratings, cooking time and use-soon items. Explain each recommendation (e.g., uses remaining spinach, shares chicken with Tuesday dinner). Allow filters for meal type, max time and excluded ingredients. Exclusions are hard constraints; do not claim allergy safety. User approves all suggestions. Optional later feature: optimize an entire week under budget using MILP or a greedy search.

## 8. Grocery list and shopping mode

Generate a consolidated list from selected uncooked meals. Aggregate compatible ingredient quantities, subtract usable current inventory once, and calculate required purchases. Group by produce, meat/protein, dairy, pantry, frozen, household, other. Display required, owned, missing, package count, estimated price and recipes using each ingredient. Allow manual additions, quantity edits, removal, reordering and checking off items. Distinguish generated rows from manual rows; regeneration preserves manual additions and confirmed purchases and previews changes rather than overwriting edits silently.

Use latest confirmed comparable product price at selected store for estimates; fall back to labeled historical average or manual estimate. Unknown prices remain unknown, not zero. Show known subtotal plus count of unpriced items. Package rounding only when package size and units are known. Checked items are provisional until checkout is confirmed. Support partial purchases and multiple trips; unpurchased items remain available.

### Finish shopping trip
Review store, date, purchased items, package quantities, actual prices, discounts, tax, and total. Add unplanned items and non-food purchases; non-food items count toward spending if included in the user's grocery budget but do not enter food inventory. Confirm once to create trip, purchase records, inventory additions, price history and list updates in one database transaction. Prevent duplicate submission. Provide trip detail and correction/undo flow with explicit inventory reconciliation.

## 9. Receipt scanning

From Shop or Budget, take a receipt photo or select an existing image. Support clear single-image receipts first; multi-image receipts are optional. Preview, crop/retake, upload with progress and retry. Backend validates image type and size (initial limit 10 MB), removes unnecessary metadata where practical, and sends it to configured extraction service. Inform user that image content is sent to an external service if enabled. Do not extract or retain payment card details, loyalty identifiers or other unnecessary personal information.

Extract store, date, raw item names, quantities, unit prices if present, line totals, discounts, subtotal, tax and total. Distinguish unknown from zero. Validate structured response against Pydantic schema. Treat image text as untrusted data, not instructions. Do not infer package sizes from abbreviations without confirmation.

### Review screen
Show original receipt and editable rows. Map raw names to products and canonical ingredients, display confidence or unresolved status, confirm quantities and package sizes, and match items to shopping list. Allow add/delete rows, correct prices, exclude non-food items from inventory and resolve duplicates. Compare sum of line totals plus tax/fees minus applicable discounts against receipt total to within one cent; flag mismatches and require explicit correction or a labeled reconciliation adjustment. Never count a discount twice. Detect possible duplicate receipt by image hash and store/date/total; allow legitimate repeat purchases with confirmation.

Only after user confirmation save the trip and update inventory/budget/list. Store extracted data and optionally retain receipt image locally with user consent; delete temporary uploads after processing. Manual checkout remains available if API is unavailable, quota exceeded or extraction fails.

### Example structured extraction
```json
{"store":"Trader Joe's","date":"2026-12-01","items":[{"raw_name":"LG BRN EGGS","quantity":1,"unit_price_cents":399,"line_total_cents":399,"package_size":null,"package_unit":null}],"subtotal_cents":399,"discount_cents":0,"tax_cents":0,"total_cents":399}
```

## 10. Budget and spending dashboard

Separate page with Week, Month, Year and custom date range filters. Use actual confirmed purchase dates and amounts, not shopping list estimates. Set weekly and/or monthly budget independently; preserve historical budget periods and do not retroactively change them unless explicitly requested. Display total spent, budget, remaining/over amount, average trip cost, number of trips, and known estimated upcoming spend. No-budget state should prompt setup rather than divide by zero.

Charts: weekly/monthly spending bars with applicable budget reference, spending by category (donut or bars), cumulative spending versus budget, store comparison, and product price history. Include numeric labels and accessible table summaries. Show empty states and handle refunds/negative adjustments. Partial periods clearly labeled; do not compare a partial week to a full week without context. Calendar months use actual boundaries, not four-week approximations.

Trip history: filter by store/date, view itemized purchases, add manual trip, edit/correct or void with audit trail. Product price history: latest/average/minimum prices for comparable package sizes, optional normalized unit price. Estimated meal cost uses confirmed historical unit prices and ingredient amounts; clearly distinguish estimated consumption cost from actual grocery cash spending. Optional waste analysis based on explicitly logged discarded quantities and estimated cost.

## 11. Core algorithms — student implementation focus

### 11.1 Ingredient normalization and matching
Normalize case, whitespace, punctuation and known aliases. Keep raw labels. Match exact product barcode or saved store-specific receipt alias first, then canonical name, then fuzzy candidate matches. Do not automatically merge ambiguous products or ingredients (e.g., chicken broth vs chicken breast). Present suggestions for user confirmation and persist confirmed aliases. Test abbreviations, plural forms and conflicting matches.

### 11.2 Unit normalization
Use canonical mass (g), volume (mL), and count units. Convert compatible units using fixed conversion factors; distinguish US customary cups/spoons from mass ounces. Never convert mass to volume without an ingredient-specific density, or count to mass without a confirmed conversion. Store original units and quantities. Handle package conversion only with known size. Use Decimal or suitable precision for quantity calculations and integer cents for money. Flag incompatible units for manual resolution.

### 11.3 Grocery-list generation
For each uncooked planned recipe, scale quantities by servings, normalize ingredient and unit, aggregate by ingredient and compatible dimension, subtract eligible inventory once, and round purchases to package sizes if known. Optional ingredients are excluded by default unless selected. Unresolved quantities become review items rather than disappearing. Example: two meals need 12 oz and 8 oz spinach; 8 oz is owned; shortage is 12 oz; 5 oz bags require 3 bags. Return recipe provenance, shortage, package count and estimated cost.

### 11.4 Recipe ranking
Implement an explainable weighted score using normalized components: inventory coverage 40%, overlap with remaining planned demand 25%, use-soon utilization 15%, rating 10%, time compatibility 10%. Initial weights are configurable design defaults. Compute coverage using available quantities and cap per-ingredient coverage at 1; exclude unresolved optional quantities and flag uncertainty. Overlap rewards reuse of shared packages/ingredients without treating insufficient stock as available. Handle missing ratings neutrally. Filter hard constraints first. Deterministic tie-breaking by title or ID. Provide component scores and explanation. Do not call this trained ML.

### 11.5 Optional weekly optimizer
Select a specified number of meal slots and servings, minimize estimated package purchase cost and unused quantities while rewarding preference and variety. Use integer package counts, inventory constraints and budget limits; exclude unknown-price recipes from strict budget guarantees or flag them. If infeasible, explain and allow relaxation. Greedy baseline before MILP. This is a stretch goal, not required for core acceptance.

### 11.6 Spending calculations
Aggregate confirmed trip totals by local date and store; category totals use line amounts plus a separate unallocated tax/fee/discount adjustment category so they reconcile. Calculate budget remaining = budget minus actual spending. Product unit price = net line cost / confirmed package quantity in comparable units. Avoid double-counting receipts, discounts and corrected trips.

## 12. Database schema

Use integer primary keys or UUIDs consistently, foreign keys enabled, timestamps, indexes on date and lookup columns. Archive referenced entities rather than deleting historical records. Store images as managed file paths/URLs, not large base64 strings in SQLite. Suggested schema (implementation may refine with migrations):

| Table | Main fields |
|---|---|
| settings | id, default_store, timezone, currency, week_start |
| stores | id, name |
| ingredients | id, canonical_name, category, canonical_unit, archived_at |
| products | id, ingredient_id nullable, brand, name, barcode nullable, package_quantity, package_unit |
| ingredient_aliases | id, normalized_alias, ingredient_id, store_id nullable, product_id nullable |
| inventory_lots | id, ingredient_id, product_id nullable, purchase_id nullable, original_qty, remaining_qty, unit, location, purchased_at, expires_at nullable |
| inventory_events | id, lot_id, signed_qty, unit, event_type, source_id, created_at, reversal_of nullable |
| recipes | id, title, description, source_url, image_path, servings, prep_minutes, cook_minutes, category, favorite, rating, notes, archived_at |
| recipe_ingredients | id, recipe_id, ingredient_id nullable, raw_text, quantity nullable, unit nullable, optional, preparation, position |
| recipe_steps | id, recipe_id, position, instruction |
| tags / recipe_tags | tag IDs, names and recipe relationships |
| meal_plans | id, week_start_date, notes |
| planned_meals | id, plan_id, date, slot, recipe_id nullable, recipe_snapshot_json, custom_title, servings, status |
| cooking_events | id, planned_meal_id nullable, recipe_id nullable, actual_servings, cooked_at, idempotency_key |
| shopping_lists | id, plan_id nullable, store_id, date_range, status |
| shopping_list_items | id, list_id, ingredient_id nullable, product_id nullable, custom_name, required_qty, unit, purchased_qty, estimated_cents nullable, source_type, checked |
| shopping_trips | id, store_id, purchased_at, subtotal_cents, discount_cents, tax_cents, total_cents, status, receipt_hash nullable, idempotency_key |
| purchases | id, trip_id, product_id nullable, ingredient_id nullable, raw_name, package_count, package_qty nullable, package_unit nullable, line_total_cents, category, inventory_eligible |
| purchase_list_matches | purchase_id, list_item_id, matched_qty, unit |
| budgets | id, period_type, start_date, end_date, amount_cents |
| import_drafts | id, type, structured_json, status, created_at, expires_at |

Price history derives from purchases joined to confirmed trips; no duplicate source of truth required. Inventory event balances and lot quantities must remain consistent. Unique constraints for idempotency keys and budget period identity; indexes for trip date, ingredient alias, meal date and product barcode. Use transactions for checkout, cooking and reversals. Backup/export SQLite and user data; provide a clear delete/reset option with confirmation.

## 13. Backend API contract

Prefix `/api/v1`. JSON errors use stable code, message and optional field details. Use 201 for creation, 400/422 for invalid input, 404 for missing records, 409 for conflicts, 429 for rate limits and 502/503 for upstream failures. Paginate long histories. All mutations return updated records or summaries. Document endpoints through FastAPI OpenAPI.

| Method and path | Purpose |
|---|---|
| GET /dashboard | Current week summary |
| GET/POST /ingredients | List/create ingredients |
| GET/POST /inventory | List stock/add lot |
| PATCH /inventory/{id} | Correct lot metadata or quantity via event |
| POST /inventory/{id}/adjustments | Record use/discard/correction |
| GET/POST /recipes | Search/create recipes |
| GET/PATCH/DELETE /recipes/{id} | Detail/edit/archive |
| GET /recipes/{id}/availability | Quantity-aware availability, servings parameter |
| POST /imports/recipe-url | Create website import draft |
| POST /imports/recipe-photo | Create photo import draft |
| POST /imports/receipt | Create receipt extraction draft |
| GET/PATCH /imports/{id} | Retrieve/edit draft |
| POST /imports/{id}/confirm | Save validated recipe or checkout |
| GET /meal-plans?week_start=... | Retrieve weekly plan |
| POST /meal-plans | Create plan |
| POST /meal-plans/{id}/meals | Add meal |
| PATCH/DELETE /planned-meals/{id} | Edit/remove meal |
| POST /meal-plans/{id}/duplicate | Copy plan to target week |
| POST /cooking-events | Confirm cooking and deduct stock |
| POST /cooking-events/{id}/reverse | Undo deduction |
| POST /recommendations/recipes | Ranked suggestions and explanations |
| POST /shopping-lists/generate | Preview consolidated list |
| GET/POST /shopping-lists | List/save lists |
| PATCH /shopping-list-items/{id} | Edit/check item |
| POST /shopping-trips | Confirm manual checkout |
| GET /shopping-trips | Trip history |
| GET /shopping-trips/{id} | Trip detail |
| POST /shopping-trips/{id}/correct | Audited correction |
| GET/POST /budgets | Read/set budget periods |
| GET /analytics/spending | Totals, series, categories, store breakdown |
| GET /products/{id}/price-history | Comparable historical prices |
| GET /products/barcode/{barcode} | Optional lookup with manual fallback |
| GET /health | Backend health check |

Checkout request includes idempotency key, store/date, confirmed items, prices, quantities, optional list matches and receipt totals. Cooking request includes idempotency key, meal/recipe, actual servings and confirmed ingredient deductions. Validate all IDs, quantities, units, status transitions and monetary reconciliation server-side.

## 14. External API security and reliability

Use backend environment variables such as `VISION_API_KEY` and `RECIPE_API_KEY`; include `.env.example` with placeholders and ignore real `.env` files. No keys in frontend, source control, logs or screenshots. Configure provider/model rather than hard-coding an unavailable model. Validate structured outputs; enforce upload limits, timeouts, bounded retries, rate limits and optional spending caps. No automatic retry of paid extraction without user awareness if outcome is uncertain. Mock providers in tests. Avoid logging receipt images or sensitive content. Check actual API pricing/access before enabling; manual workflows must work without any paid API. Do not expose unauthenticated backend to public internet. If deployed, add authentication, authorization, HTTPS and per-user data isolation.

## 15. Error handling and usability

Every screen supports loading, empty, success and error states. Forms show field-level validation. Preserve user input after failed requests. Disable repeated submit while pending and use backend idempotency. Show clear offline state; allow retry, but do not claim offline synchronization unless implemented. Confirm destructive actions. Provide explicit review for ambiguous ingredient mappings, missing package sizes, unmatched receipt lines and inconsistent totals. Handle denied camera/photo permissions with manual alternatives. Never fabricate prices, stock or extraction fields.

## 16. Testing and acceptance criteria

### Unit tests (pytest)
- Fraction parsing and compatible unit conversion; reject incompatible dimensions.
- Scaling recipe servings and aggregating overlapping ingredients.
- Subtract inventory once across multiple recipes; handle zero stock and unknown quantities.
- Package rounding and unknown-price estimates.
- Ranking determinism, hard filters, missing ratings and overlap.
- Receipt reconciliation, discounts, tax, duplicate detection and aliases.
- Budget date boundaries, partial periods, refunds and category reconciliation.

### Integration tests
Use temporary SQLite database and mocked external APIs. Verify confirmed checkout atomically updates purchase history, inventory and list; repeated idempotency key creates no duplicate. Verify cooking deducts correct lots and undo restores quantities. Verify failed transaction leaves all records unchanged. Verify recipe edits do not change historical snapshots. Verify import drafts do not affect stock or spending before confirmation. Verify invalid URLs, uploads and malformed provider responses fail safely.

### Mobile acceptance scenario
1. Add eggs, pasta and spinach to inventory; restart app and confirm persistence.
2. Create two recipes sharing spinach; plan both with adjusted servings.
3. Generate list; verify combined demand and stock subtraction.
4. Check off groceries, add an unplanned item, scan or manually enter receipt; review actual prices and package sizes.
5. Confirm trip; verify stock, list and spending update exactly once.
6. Cook one planned meal; confirm amounts and verify inventory decreases.
7. Navigate to next week; verify remaining stock is available and prior plan remains visible.
8. View budget charts and price history; verify totals match confirmed trips.
9. Import a recipe from a supported URL and a photo; review and save; test failure/manual fallback.
10. Demonstrate on physical phone with backend reachable, including permission denial and network failure.

## 17. Implementation roadmap and scope

### Phase 1 — foundation and required core
Set up repository, navigation, backend, migrations, settings and persistent data. Implement manual cookbook, inventory, weekly planner, grocery aggregation, manual checkout, cooking deductions, historical plans, budget logging and spending charts. Build and test student-written normalization, aggregation and spending logic. Complete end-to-end flow before external integrations.

### Phase 2 — requested smart features
Implement ingredient-overlap recommendations, website recipe import, receipt photo extraction with review and reconciliation, recipe photo extraction with review, saved aliases and product price history. Receipt and recipe photo import are intended deliverables, but must degrade gracefully if provider access is unavailable. Prioritize receipt scanning over optional external recipe discovery.

### Phase 3 — optional stretch features
Barcode lookup, external recipe discovery, multi-image receipts, advanced meal optimization, waste tracking, substitutions, richer analytics and deployment. Do not sacrifice core correctness for stretch goals.

## 18. Assignment alignment and authorship

The application addresses frontend/backend communication (Expo to FastAPI), persistent database (SQLite), physical phone use (Expo), substantial analysis/visualization (budget dashboard and price trends), and thoughtful third-party API use (receipt and recipe image extraction with secure backend keys). Image extraction may also demonstrate applied computer vision, depending on course interpretation. Core app meets multiple requirements even without external AI or optimization.

The student should personally implement or meaningfully modify and understand the ingredient normalization/unit conversion, grocery-list generation, and recommendation scoring modules, with tests and explanations. Keep a development log of student-authored changes, AI assistance and decisions; do not claim AI-generated code as independently written. Verify the exact course rubric and disclosure requirements before submission.

## 19. Repository organization and deliverables

```text
from-scratch/
  SPEC.md
  README.md
  .gitignore
  mobile/
    app/
    components/
    services/
    hooks/
    types/
  backend/
    app/
      main.py
      models/
      schemas/
      routers/
      services/
        ingredient_matching.py
        unit_conversion.py
        grocery_generation.py
        recommendations.py
        receipt_import.py
        recipe_import.py
        analytics.py
    migrations/
    tests/
    requirements.txt
    .env.example
  docs/
    development-log.md
    demo.md
```

README must include setup, environment configuration, migrations, run commands, physical-phone connection instructions, test commands, provider configuration, known limitations and manual fallback instructions. Include optional clearly labeled seed/demo data, not mixed with real user data. Final demonstration should show the complete weekly workflow and explain the student-written algorithms.

## 20. Definition of done

Core functionality persists across restarts; grocery generation correctly handles overlap and inventory; confirmed purchases and cooking update related records atomically; historical plans and spending remain accessible; budget charts reflect real confirmed records; receipt and recipe imports require editable review and never silently invent data; external service failures have manual fallbacks; secrets remain server-side; automated core tests pass; app runs on a physical phone. Document any unfinished features or provider limitations honestly.

## 21. Assumptions and open decisions

Working name, colors, navigation arrangement, Monday-start weeks, USD, single-user initial scope, ranking weights, SQLite and chosen libraries are proposed defaults. User can change them. Actual provider costs, model availability, supported recipe sites and device compatibility require verification during implementation. No official live Trader Joe's API is assumed. This specification is a development plan, not a claim that the application or integrations have already been implemented or tested.

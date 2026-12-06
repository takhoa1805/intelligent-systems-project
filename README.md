# Signal Shop

Signal Shop is a full-stack digital electronics storefront built for the Intelligent Systems course lab. Customers can browse and search products, open detailed product pages, receive contextual recommendations, manage a persistent cart, and complete a demo checkout. Administrators can view sales analytics and create, edit, or soft-delete catalog products.

Behind the store sits a hybrid recommender. A data warehouse turns purchases into training data; a Python pipeline learns association rules (which products are bought together) and word embeddings (which products are described alike), evaluates them, and publishes a version that the API serves on the home page, product pages and cart. Interaction histories are outside the report scope.

## System components

| Component | Folder | Technology | Runs as / port | Role |
| --- | --- | --- | --- | --- |
| Web client | `client/` | React 19, Vite, React Router, Recharts | Vite dev server, **5173** | Storefront, cart and checkout; admin dashboard; data-science workspace (preview) |
| REST API | `server/` | Node.js, Express 4, TypeScript, Zod, Prisma | Node process, **4000** | Catalogue, orders, admin analytics, recommendations (`/api/*`) |
| Operational database | `server/db/migrations/` | PostgreSQL 16, Flyway | Docker `db`, **5432** | Store data, imported Olist dataset, published recommendation tables (`rec_*`) |
| Data warehouse | `warehouse/` | PostgreSQL 16, Python 3.12, dbt 1.9 | Docker `warehouse`, **5433**; one-shot `dw-pipeline` | Tested star schema and marts for reporting and ML ([details](#data-warehouse)) |
| Recommender pipeline | `ml/` | Python 3.12, mlxtend, gensim | One-shot Docker `ml-pipeline` | Trains, evaluates, publishes and activates model versions ([details](#recommender-pipeline)) |
| Experiment tracking | — | MLflow 2.19 | Docker `mlflow`, **5001** | Parameters, metrics and files of every training run |
| Dataset | `dataset/` | 9 Olist CSV files | Mounted read-only into `db` | Source of historical orders and products |

Data flows one way: the store writes orders to the operational database → `npm run dw:refresh`
copies and validates them into the warehouse → `npm run ml:run` trains on the warehouse marts and
writes `rec_*` tables back to the operational database → the API serves the **active** version.
Everything except Node.js runs in Docker, so no local Python or PostgreSQL is needed.

## Report mockup preview

Open [Report preview](http://localhost:5173/admin?preview=1) for consistent sample
sales/orders, explained product and basket recommendations, order inspection and
an interactive Data Science workspace. AI outputs and experiment metrics are
illustrative. The header's **Exit preview** returns to live data. See
[the capture guide](docs/MOCKUP_GUIDE.md) for screen URLs and prototype scope.

## Documentation

- [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) — Mermaid diagrams of all current entities,
  stored fields, relationships, and composite unique keys.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system architecture: C4 views, module anatomy, data
  model, runtime flows, the recommendation seam, the target ML topology, and ADRs.
- [`docs/ML_STACK.md`](docs/ML_STACK.md) — the machine-learning stack for Association Rules Mining,
  Recommender Systems and Word Embedding: libraries, algorithms, hyper-parameters, published
  artefacts, evaluation, and the four-week delivery plan.
- [`docs/OLIST_IMPLEMENTATION.md`](docs/OLIST_IMPLEMENTATION.md) — dataset entities, generated
  catalog rules, import migrations, source provenance, and validation.
- [`docs/OLIST_DATA_MODEL_ANALYSIS.md`](docs/OLIST_DATA_MODEL_ANALYSIS.md) — the original dataset
  assessment and ML limitations; [`docs/OLIST_DATA_PROFILE.json`](docs/OLIST_DATA_PROFILE.json)
  contains parsed counts and source-file checksums.

## Assignment alignment

The assignment requires two essays (minimum 1,000 words each), one lab containing a problem statement, documented dataset, source code and output explanation, four weekly learning journals, and analysis of results. This repository is the implementation foundation for a lab combining:

1. **Association Rule Mining** — learn frequently co-purchased items and generate explainable “bought together” candidates.
2. **Word Embeddings** — rank semantically similar products from names, descriptions, categories and tags.

`/api/recommendations` serves the active trained model version (see [Recommender pipeline](#recommender-pipeline)) and falls back to the original placeholder when no version is active. The home, product-page and cart shelves and the admin model panel read this API; the curated examples in `client/src/prototype/data.js` are used only in offline and report-preview mode.

## Stack

- React 19 + Vite
- Express 4 + strict TypeScript + Prisma ORM
- PostgreSQL 16 in Docker
- Recharts for admin analytics
- Plain CSS design system (responsive, no image assets required)
- Data warehouse: dbt 1.9 on PostgreSQL 16 (Python 3.12 in Docker)
- Recommender: mlxtend (FP-Growth, Apriori), gensim (Word2Vec / FastText), MLflow tracking

## Run locally

Requirements: Node.js 20+, npm, Docker Desktop (or Docker Engine with Compose).

```bash
cp .env.example .env
npm install
npm run db:start
npm run dev
```

Open:

- Storefront: http://localhost:5173
- Admin dashboard: http://localhost:5173/admin
- API health: http://localhost:4000/api/health

`npm run db:start` starts PostgreSQL, waits for it to become healthy, and applies every pending Flyway migration. V4 adds the Olist marketplace entities; V5 imports all nine CSVs from `dataset/` through a read-only database mount. The first import includes approximately 1.55 million source records and takes longer than the original demo-only startup. Existing databases receive the additive migrations without removing their volume. To recreate all data from scratch, run `docker compose down -v` and then `npm run db:start` (this permanently removes the local database volume).

If the API is not running, the storefront automatically enters preview mode with a local mock catalog. Orders and added products are not persisted in preview mode.

### Run the whole system (store + warehouse + recommender)

After the steps above (database loaded, `npm run dev` running in another terminal):

```bash
npm run dw:start              # 1. start the warehouse database (port 5433)
npm run dw:refresh            # 2. load it (first run ~1 min; builds the image)
npm run ml:start              # 3. start MLflow (http://localhost:5001)
npm run ml:run                # 4. train + evaluate a new version, e.g. hybrid-v3 (~1 min)
npm run ml:review             # 5. export the similar-product review sheet; fill it in, then
npm run ml:review -- --import #    import the judgements
npm run ml:publish            # 6. check the acceptance criteria
npm run ml:activate -- hybrid-v3   # 7. serve it (use the version name printed by ml:run)
```

Reload the storefront: product pages, the cart and the home page now show the model's
recommendations with a reason per item, and **Admin → Recommendation model** shows the active
version. Until a version is activated, the API serves a simple category-based placeholder.
`npm run db:stop` stops all containers (data is kept in Docker volumes).

## Useful scripts

```bash
npm run dev       # run API and web app together
npm run build     # production client build
npm run start     # API only
npm run db:start  # start PostgreSQL
npm run db:migrate # apply pending Flyway migrations
npm run db:info    # inspect Flyway migration status
npm run db:stop   # stop containers
npm run db:test   # test all migrations and Olist assertions in an isolated temporary database
npm run test:catalog -w server # read-only API checks; requires running database and API
npm run dw:status  # warehouse batches and table sizes   (see "Data warehouse")
npm run ml:list    # model versions and key metrics      (see "Recommender pipeline")
```

## Testing

| What | Command | Needs | Checks |
| --- | --- | --- | --- |
| Types and build | `npm run typecheck -w server` and `npm run build` | `npm install` | Strict TypeScript of the API; production build of the client |
| Migrations and import | `npm run db:test` | Docker | All Flyway migrations and Olist import assertions in a throw-away database |
| API integration | `npm run test:catalog -w server` | Database and API running (`npm run dev`) | Paging, filters and validation of catalogue endpoints; admin aggregates reconcile with orders and line items; the order list filters by every stored status; recommendations are bounded, unique, active and in score order; invalid strategies, out-of-range ids, malformed URLs and unsupported charsets are answered with 4xx |
| Warehouse data quality | runs on every `npm run dw:refresh`; or `npm run dw:dbt -- test` | Warehouse loaded | 51 dbt tests: keys, relationships, accepted statuses, non-negative amounts, completeness and reconciliation |
| Pipeline regressions | `npm run ml:test` | Docker | Tokeniser, train/test window, minimum-count threshold and the review-sheet overwrite guard on small synthetic inputs; no database needed |
| Model quality | `npm run ml:run` (or `npm run ml:evaluate`) | Warehouse loaded, MLflow running | Basket completion (precision, recall, hit rate, coverage at K) against the popularity baseline; acceptance criteria checked by `ml:publish` |

The integration tests are read-only. To point them at an API on another port, set
`CATALOG_TEST_URL`, e.g. `CATALOG_TEST_URL=http://localhost:4011 npm run test:catalog -w server`.

**Manual check in the browser** (with a model version active):

1. Home page: the *Popular right now* shelf shows the model version in its label.
2. A product page: *Frequently bought together* lists items with reasons such as
   "Bought together in 2 orders (confidence 50%, lift …)" or "Similar product text"; the
   *Similar products* tab shows embedding neighbours. Product 154 has an association rule in `hybrid-v2`.
3. Add the product to the cart: *Complete your basket* suggests two items that are not in the cart.
4. **Admin**: the *Recommendation model* panel shows the active version, fusion weights and recall.
5. Run `npm run ml -- deactivate` and reload: the shelves say no trained model is active, and the
   admin panel shows *None active*.

## Data warehouse

A separate PostgreSQL database (`signal_dw`, service `warehouse`, host port **5433**) holds a
star schema built from the operational database. It feeds the admin sales reports and the
ML pipeline; the storefront never reads from it. Code lives in [`warehouse/`](warehouse/):
`dw.py` (extract and batch log) and a dbt project in `warehouse/dbt/`. Everything runs
inside Docker (Python 3.12 + dbt), so no local Python is needed.

```bash
npm run db:start          # operational database (once)
npm run dw:start          # start the warehouse database
npm run dw:refresh        # extract changes -> dbt build -> tests -> record the batch
npm run dw:status         # recent batches and table sizes
npm run dw:refresh:full   # reload everything (keeps product history)
npm run dw:dbt -- test    # any dbt command, e.g. `-- docs generate`, `-- ls`
```

**How a refresh works.** Refreshes are run by hand (no scheduler). The first one is a full
load (about 1 minute including the image build). Later ones copy only products updated and
orders created since the last *successful* batch, then run `dbt build`:

| Layer (schema) | Contents |
| --- | --- |
| `raw` | Copies of `categories`, `products`, `orders`, `order_items`, tagged with `_batch_id` |
| `staging` | Cleaned views: one purchase timestamp per order, `is_completed` / `is_sales` flags |
| `snapshots` | `snap_products`: history of name, category, price and active flag |
| `core` | `fact_order_line` (one row per purchased line), `dim_product` (type 2), `dim_category`, `dim_date` |
| `marts` | Admin: `mart_sales_daily`, `mart_product_performance`, `mart_category_sales`. ML: `mart_baskets`, `mart_product_text` |
| `meta` | `load_batches`: mode, status, rows extracted, dbt quality report per refresh |

51 dbt tests (keys, relationships, accepted statuses, non-negative amounts, completeness
and reconciliation) run on every refresh. If any fails, the batch is marked `failed`,
downstream tables keep their last good version, and the next refresh retries the same
changes. Completed orders are `delivered` (Olist) and `paid` (storefront); change them in
`warehouse/dbt/dbt_project.yml` (`vars`).

**Connect** with any SQL client: `postgresql://postgres:postgres@localhost:5433/signal_dw`
(also in `.env.example` as `WAREHOUSE_URL`). Example: `select * from marts.mart_baskets limit 5;`

**Add or change a model:** edit SQL under `warehouse/dbt/models/`, add tests in the
neighbouring `_*.yml`, then `npm run dw:refresh`. No image rebuild is needed for SQL or
`dw.py` changes (the folder is mounted). To wipe the warehouse:
`docker compose rm -sf warehouse && docker volume rm intelligent-systems-project_signal_shop_dw_data`
(the volume prefix is the folder name; this permanently deletes warehouse data).

Known limits: order status changes after loading are not picked up incrementally (orders are
immutable in this app; use `dw:refresh:full`); a product version starts at the product's last
`updated_at` seen at refresh time, so two edits between refreshes collapse into one version.

## Recommender pipeline

Python code in [`ml/`](ml/) trains the two recommendation models from the warehouse marts,
evaluates them, and publishes versioned results that the API serves. It runs in Docker
(Python 3.12: mlxtend, gensim, MLflow); no local Python is needed.

- **Association rules** (FP-Growth, mlxtend) on completed baskets, at product level and at
  category level, with support, confidence and lift. Apriori re-mines the category itemsets as
  a cross-check (they must be identical).
- **Word embeddings** (gensim Word2Vec, or FastText) trained on the product text; a product
  vector is the tf-idf weighted mean of its word vectors; neighbours by cosine similarity.
- **Hybrid**: rule, category-rule and embedding candidates fused by weighted reciprocal rank,
  topped up with popular products. Lists are precomputed for every product and for three
  strategies (`hybrid`, `rules`, `similar`).

```bash
npm run db:start && npm run dw:start && npm run dw:refresh   # data must be in the warehouse
npm run ml:start              # MLflow tracking server, UI at http://localhost:5001
npm run ml:run                # train a new version (e.g. hybrid-v3) and evaluate it (~1 min)
npm run ml:list               # versions, status and key metrics
npm run ml:review             # export the blind similar-product review sheet to ml/reviews/
# fill the `relevant` column (1/0) in ml/reviews/<version>-review.csv, then:
npm run ml:review -- --import # score the review (embedding vs same-category baseline)
# exporting again refuses to erase filled judgements; `npm run ml:review -- --force` replaces the sheet
npm run ml:publish            # check acceptance criteria -> published or rejected
npm run ml:activate -- hybrid-v3   # the API now serves this version
npm run ml -- deactivate      # back to the placeholder; also: ml -- show|evaluate|delete <version>
```

**Lifecycle.** `training -> trained -> evaluated -> published | rejected`, and one published
version can be active. Everything a run uses is set in
[`ml/config/experiment.yml`](ml/config/experiment.yml): split date, thresholds, embedding
hyper-parameters, fusion weights, list length K and the acceptance criteria. The whole file is
stored with the version before evaluation. `publish` refuses a version without evaluation or
review results, and rejects it if a criterion fails.

**Evaluation.** Baskets bought before `test_from` (default 2018-06-01) train the models.
Each multi-product basket from then until `test_to` (default 2018-09-01, the end of the Olist
history) is split into one context product and the rest as targets; later orders, such as
storefront checkouts, are in neither set.
Precision, recall, hit rate at K and catalogue coverage are reported for `popular` (baseline),
`rules`, `similar` and `hybrid`. The similar-product review is manual: reviewers judge a fixed,
seeded sample without seeing which method suggested each product.

**Where things are stored**

| Place | Contents |
| --- | --- |
| Operational DB `rec_model_versions` | version, status, active flag, config, dataset stats, metrics, acceptance results, MLflow run id |
| `rec_rules`, `rec_similar_products`, `rec_popular` | mined rules, embedding neighbours, popularity per version |
| `rec_recommendations` | final ranked lists per product and strategy (what the API and evaluation read) |
| MLflow (volume `signal_shop_mlflow`) | parameters, metrics, rule CSVs, the trained embedding model, review sheets |

**API.** `GET /api/recommendations?productId=&limit=&strategy=hybrid|rules|similar` returns
items with `score`, `source` (`rule`, `category`, `similar`, `popular`) and a readable
`reason`; `GET /api/recommendations/model` describes the active version.

**Change something:** edit `ml/config/experiment.yml` (or code in `ml/signal_ml/`), then
`npm run ml:run`; code is mounted, so only `requirements.txt` changes need a rebuild
(`ml:run` rebuilds anyway). Each version stores about 1.2 million list rows; delete versions
you no longer need with `npm run ml -- delete <version>`.

Known limits: product text is generated from templates, so embedding neighbours almost always
share the category; few baskets contain several products, so product rules cover under 1% of
products and most lists rely on the embedding and popularity.

## Backend structure

The API is organized by feature under `server/src/modules`. Each feature keeps HTTP controllers, business rules, and Prisma repositories separate. Shared configuration, error handling, and transaction helpers live outside the feature modules.

```text
server/
├── db/migrations/          # versioned Flyway SQL (V1, V2, ...)
├── prisma/schema.prisma    # ORM models mapped to the Flyway schema
└── src/
    ├── config/             # environment and PostgreSQL pool
    ├── middleware/         # HTTP error and 404 handling
    ├── modules/            # products, orders, events, admin, ...
    │   └── *.dto.ts        # validated request and stable response contracts
    ├── shared/             # reusable server utilities
    ├── app.js              # Express composition
    └── server.js           # process lifecycle
```

When schema or seed data changes, add a new migration; do not edit a migration that has already been applied. Examples: `V3__add_customer_profiles.sql` or `V4__seed_more_orders.sql`.

Flyway remains the only schema migration tool. After applying a migration that changes tables or columns, update `server/prisma/schema.prisma` and run `npm run prisma:generate -w server`. Repositories use Prisma Client; the Admin dashboard uses parameterized Prisma SQL queries to aggregate historical records inside PostgreSQL.

The backend compiles with TypeScript `strict` mode. Zod validates untrusted request bodies and query parameters at runtime, DTO interfaces define service/controller contracts, and mappers keep Prisma-specific `Decimal`, `BigInt`, relations, and column naming out of the API layer.

## Data prepared for the recommender

The Olist import adds 99,441 historical orders and 32,951 products alongside the original demo.
Imported product copy, current prices, stock and ratings are seeded synthetic catalog values;
historical item prices, freight, statuses, payments, reviews and product attributes are preserved.
Imported customers use their persistent source ID as both ID and name. New marketplace entities
are modeled in Prisma and SQL without adding application screens or workflows.

Olist provides numeric title/description lengths rather than authentic product text. Only 3.31%
of delivered orders contain multiple distinct products, so the proposed 1% product-level support
threshold must be revisited. Generated product copy is demo data, not an authentic embedding corpus.
Shop and Admin catalogs use server-side pagination (24 products per page), filtering and stable
sorting. Admin aggregates run in PostgreSQL instead of loading all order items into the API.
See [`docs/CATALOG_PERFORMANCE.md`](docs/CATALOG_PERFORMANCE.md) for the changes and validation.
Historical date/currency/status-aware reporting remains separate future work.

| Table | Future use |
| --- | --- |
| `orders`, `order_items` | Market baskets for Apriori / FP-Growth rules |
| `products` | Embedding corpus: name, description, category and tags |
| `user_events` | Legacy schema retained; the storefront no longer writes interaction events |

The pipeline that uses these tables is described in [Recommender pipeline](#recommender-pipeline).

## API map

- `GET /api/products?search=&category=&sort=featured&page=1&pageSize=24`
- `GET /api/categories`
- `GET /api/recommendations?productId=&limit=4&strategy=hybrid`
- `GET /api/recommendations/model`
- `POST /api/events`
- `POST /api/orders`
- `GET /api/admin/overview`
- `GET /api/admin/orders?search=&status=all&page=1&pageSize=8`
- `GET /api/admin/orders/:id`
- `GET /api/admin/products?search=&category=&page=1&pageSize=24`
- `POST /api/admin/products`
- `PUT /api/admin/products/:id`
- `DELETE /api/admin/products/:id` (soft delete)

Both catalog endpoints return `{ items, total, page, pageSize, totalPages }`. `pageSize` is capped
at 60. Storefront sorts are `featured`, `rating`, `low`, and `high`; Admin defaults to recently
updated products. Filters and counts apply to the full active catalog, not just the visible page.

This is a course prototype, so the admin route has no authentication and checkout intentionally collects no payment information. Add authentication, authorization, migrations, validation and a payment provider before considering production use.

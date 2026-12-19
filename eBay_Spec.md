# eBay-Spezifikation / Recherche-Notizen (flohmarkt)

Stand: 2026-12-10. Erste Recherche für den eBay-Adapter (P1 nach Kleinanzeigen).
Quellen: developer.ebay.com (Inventory-API-Overview, Authorization-Guide, OAuth-Credentials),
pypi.org. Live-Verifizierung offen (App-Keys von Rolf nötig).

## 1. API-Landschaft — welche API für welchen Zweck

| API | Zweck | Auth | Für flohmarkt relevant? |
|---|---|---|---|
| **Sell APIs (Inventory/Compliance/Offer/Logistics/Marketing)** | Listings erstellen/verwalten (end-to-end Selling) | User-Token (OAuth 2.0) + App-Token | ✅ Kern für „Artikel als Listing veröffentlichen" |
| **Browse API** | Suche/Lesen von eBay-Artikeln (Kaufperspektive) | Application- **oder** User-Token | ⚠️ Nur falls wir eBay-seitig suchen wollen (Analog zu `search()` beim Kleinanzeigen-Adapter) |
| **Trading API** | Legacy (XML, >10 Jahre alt), teils noch nötig für Metadaten (`GetItem`, `SetUserPreferences`) | User-Token | Nur als Ergänzung; nicht neu darauf aufbauen |
| **Account API** | Business-Policies opt-in + erstellen (Pflicht für Inventory-API-Publishing) | User-Token | ✅ Vorbedingung für Listings |
| **Fulfillment API** | Order-Details, Shipment-Tracking | User-Token | Nur für Phase 2 (Order-Management) |
| **Sell Metadata API** |_ENABLED sites/Kategorien/EPR-Policies | User-Token | Nützlich für Kategorie-Discovery (Analog `resolve_category`) |

**Schlussfolgerung:** Für „flohmarkt → eBay verkaufen" ist der Weg
**Account-API-Policies → Inventory API (create inventory item + offer) → publish offer**
der moderne, retail-standard Pfad. Bulk-/Legacy-Import existiert (`bulkMigrateListings`), ist aber Special-Case.

## 2. Inventory-API-Datenmodell (wichtig für Mapping flohmarkt→eBay)

- **Inventory Location:** Seller braucht mind. 1 Lager-/Store-Location mit seller-definiertem `merchantLocationKey`.
- **Inventory Item:** Produkt-Details, Condition, Menge; Pflicht: seller-definierter **SKU**, unique über den gesamten Bestand.
- **Offer:** wird durch Publish zum Live-Listing. Braucht: Marketplace, Inventory Item, Location, **Kategorie-ID**, Preis/Menge, Beschreibung — und referenziert **Payment-, Fulfillment-, Return-Business-Policy**.
- **Inventory Item Group:** nur für Multiple-Variation-Listings.
- Achtung: „Fields may be optional … but become required when publishing an offer" → Validierung erst beim Publish-Call.
- Einschränkung: Über Inventory API erstellte Listings können **nicht** in Seller Hub/anderer Listing-Plattform editiert werden — nur wieder über die API.

## 3. Auth / OAuth

- OAuth 2.0; **App-Token:** client_credentials grant. **User-Token:** authorization_code + refresh_token grant.
- Credentials: developer.ebay.com → Your Account → Application Keys (App ID = Client ID, Cert ID = Client Secret), getrennt Sandbox/Production.
- Token-Lebensdauer kurz → Refresh muss automatisiert werden (Kleinanzeigen-Adapter-Pattern: Token unter `~/.kleinanzeigen_api/token.json`; für eBay analog `~/.ebay_api/token.json` o.ä. via `EBAY_TOKEN_PATH`).
- Offene Frage: eBay verlangt für Sell-APIs teils **Runtime-Keys/App-Cert** je nach Scope; Sandbox zuerst testen.

## 4. Python-Ökosystem (Lib-Rating)

| Paket | Status | Bewertung |
|---|---|---|
| **ebay-sell** (PyPI, Nov 2026, inoffiziell) | aktiv (neu!) | Kandidat — prüfen: Coverage Sell-APIs, Auth-Handling, Maintenance. Wie `kleinanzeigen-api` bei uns. |
| ebaysdk (PyPI) | tot (2020), nur Trading/Finding | ❌ veraltet, Our-Rule „keine veralteten APIs" |
| context-plugins/ebay-sell-python-sdk | unklare Aktivität | nur falls ebay-sell nicht taugt |
| eBay Open-Source-SDKs (developer.ebay.com/develop/sdks-and-widgets) | überwiegend JS/Java | ⚠️ kein aktives Python-Official-SDK für Sell APIs gefunden |

**Entscheidung offen (Rolf):** ebay-sell (PyPI) evaluieren vs. eigenen dünnen httpx-Client auf Sell-API-Rest-Basis
(Kleinanzeigen-Adapter-Muster: eigener Adapter + DI-fähiger Client).

## 5. Voraussetzungen/Klärpunkte vor Umsetzung

1. Rolf: eBay-Developer-Account + App-Keys (Sandbox zuerst) — App ID/Cert ID bleiben wie bei Kleinanzeigen **nicht** im Repo.
2. Seller-Account muss **Business Policies opt-in** sein → Account API.
3. Kategorie-Discovery: Sell Metadata API bzw. Taxonomy API → Analog `resolve_category`.
4. Rate Limits der Sell APIs recherchieren (vor Produktiv-Design).
5. Mapping festlegen: flohmarkt-Artikel → SKU-Strategie (z.B. `flohm-{pk}`), Condition→eBay-Condition-ID, Bilder (media root → eBay picture hosting?).

## 6. Nächste Schritte (Vorschlag)

- [ ] `ebay-sell` auf PyPI: Versionshistorie, Repo-Aktivität, Auth-Flow prüfen → Pin oder Eigenbau entscheiden (Rolf-Regel: aktuelle Version checken).
- [ ] Sandbox-Keys besorgen →最小 OAuth-Flow (App-Token) als Spike.
- [ ] Adapter-Spec analog `src/project/adapters/kleinanzeigen.py`: `search` (Browse API, optional), `create/update/delete`, `sync_status`, `close`; Self-Registration `"ebay"` im Adapter-Registry.
- [ ] Runtime-Deps bei Freigabe an **3 Orten** patchen: pyproject.toml + Dockerfile + Makefile pytest-docker (doktrinär aus 2026-12-10).

# Module Architecture & Layer Boundaries (`src/`)

Dokumen ini berada langsung di dalam `src/` (*Proximity Principle*) untuk menjaga batas dependensi antar proses dan modul kode Python. Seluruh aturan di bawah ini ditegakkan secara otomatis oleh `make check-arch` (`scripts/check-arch.sh` + `.harness/arch-rules.json`).

## 1. Peta Modul & Aturan Impor

```text
src/
├── common/      # Pure shared utilities: config loader, SHA-256 key hashing, structured JSONL logger
├── gateway/     # Process 1 (:8000) - Private AI Server API Gateway
└── assistant/   # Process 2 (:8001) - Office Document Assistant, Calculator, Outbox, Static UI host
```

### Invarian Dependensi (Wajib)

1. **`src/common/` bebas dari komponen aplikasi**:
   - **BOLEH** mengimpor pustaka standar Python, `pydantic`, `pyyaml`.
   - **DILARANG** mengimpor `src.gateway`, `src.assistant`, atau `fastapi`.
2. **`src/gateway/` dan `src/assistant/` adalah DUA PROSES TERPISAH**:
   - `src/gateway/` **DILARANG** mengimpor `src.assistant`.
   - `src/assistant/` **DILARANG** mengimpor `src.gateway` atau memanggil `llama-server` (`:8081` / `:8082`) secara langsung! `src/assistant/` wajib memanggil `http://127.0.0.1:8000/v1/chat/completions` dan `/v1/embeddings` melalui HTTP dengan header `Authorization: Bearer <APP_DOKUMEN_KEY>`.
3. **Zero Cloud AI & Zero Outbound Internet**:
   - Seluruh kode di `src/` **DILARANG** mengimpor SDK cloud eksternal (`anthropic`, `google.generativeai`, `cohere`, `replicate`, `huggingface_hub` network download) atau memanggil URL selain `127.0.0.1` / `localhost`.
4. **Determinisme Kalkulator (`src/assistant/calculator.py`)**:
   - `calculator.py` **DILARANG** mengimpor modul HTTP/LLM (`httpx`, `requests`, `openai`, `retrieval`, `guard`). Perhitungan capaian wajib 100% Python `Decimal` murni berbasis `config/indicator_rules.yaml`.
5. **Privasi Audit Log (`src/gateway/`)**:
   - Logger audit Gateway **DILARANG** mencatat field `messages`, `prompt`, `content`, atau kunci Bearer mentah ke `logs/gateway_audit.jsonl`.
6. **Keamanan Kunci di Browser (`frontend/` & `src/assistant/static/`)**:
   - Kode frontend **DILARANG** menyimpan atau membundel API key `app_dokumen` (`VITE_API_KEY`, hardcoded Bearer secret) dan **DILARANG** memuat aset dari CDN internet (`https://fonts.googleapis.com`, `https://cdn.`, `https://api.iconify.design`).
